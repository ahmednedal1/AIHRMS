import logging
import time
from dataclasses import dataclass
from typing import Optional

from django.conf import settings

from core.services.interview_session_service import InterviewSessionService
from core.services.pipeline_service import PipelineService, ResolutionError

logger = logging.getLogger(__name__)

MAX_WHATSAPP_CHARS = 1500

HELP_TEXT = (
    "AI-HRMS bot\n\n"
    "Send one of these:\n"
    "  run <candidate> ; <job>   -> screen + interview questions\n"
    "  get <candidate> ; <job>   -> fetch the latest stored results\n"
    "  send <candidate> ; <job>  -> send the interview to the candidate\n\n"
    "Candidate and job can be an id or a name.\n"
    "Examples:\n"
    "  run Jane Doe ; Backend Engineer\n"
    "  get 1 ; 2\n"
    "  send Jane Doe ; Backend Engineer"
)


@dataclass
class ParsedCommand:
    action: Optional[str] = None
    candidate_ref: str = ""
    job_ref: str = ""
    error: str = ""


def split_message(text: str, limit: int = MAX_WHATSAPP_CHARS) -> list:
    return [text[i:i + limit] for i in range(0, len(text), limit)]


class WhatsAppService:
    @staticmethod
    def parse(body: str) -> ParsedCommand:
        text = (body or "").strip()

        if not text or text.lower() == "help":
            return ParsedCommand(action="help")

        first_word, _, rest = text.partition(" ")
        if first_word.lower() in ("run", "get", "send"):
            action = first_word.lower()
            text = rest.strip()
        else:
            action = None

        if ";" not in text:
            return ParsedCommand(
                action=None,
                error=(
                    "Please separate the candidate and job with ';'.\n"
                    "Example: run Jane Doe ; Backend Engineer"
                ),
            )

        candidate_ref, _, job_ref = text.partition(";")
        candidate_ref = candidate_ref.strip()
        job_ref = job_ref.strip()

        if not candidate_ref or not job_ref:
            return ParsedCommand(
                action=None,
                error="I need BOTH a candidate and a job.\nExample: run 1 ; 2",
            )

        if action is None:
            both_are_ids = candidate_ref.isdigit() and job_ref.isdigit()
            action = "get" if both_are_ids else "run"

        return ParsedCommand(
            action=action,
            candidate_ref=candidate_ref,
            job_ref=job_ref,
        )

    @staticmethod
    def handle(parsed: ParsedCommand, from_number: str = "") -> str:
        if parsed.action == "help":
            return HELP_TEXT
        if parsed.error:
            return "⚠️ " + parsed.error + "\n\nSend 'help' for usage."

        try:
            candidate = PipelineService.resolve_candidate(parsed.candidate_ref)
            job = PipelineService.resolve_job(parsed.job_ref)
        except ResolutionError as exc:
            return "⚠️ " + str(exc)

        if parsed.action == "send":
            if not WhatsAppService.can_send():
                return "WhatsApp is not configured, so I can't message the candidate."
            try:
                session, invite = InterviewSessionService.send_invite(
                    candidate, job, hr_number=from_number
                )
            except ValueError as exc:
                return "⚠️ " + str(exc)

            try:
                WhatsAppService.send("whatsapp:" + session.candidate_number, invite)
            except Exception as exc:
                logger.exception("Failed to send WhatsApp interview invite")
                return f"⚠️ Interview session created, but invite failed to send: {exc}"

            return (
                f"✅ Interview sent to {candidate.full_name} "
                f"({session.total_questions} questions). I'll message you when it's scored."
            )

        try:
            if parsed.action == "get":
                screening, questions = PipelineService.latest(candidate, job)
                if screening is None:
                    return (
                        f"No screening found yet for {candidate.full_name} / {job.title}.\n"
                        f"Send: run {candidate.id} ; {job.id}"
                    )
            else:
                screening, questions = PipelineService.run(candidate, job)
        except Exception as exc:
            logger.exception("WhatsApp pipeline failed")
            return f"⚠️ Something went wrong: {exc}"

        return WhatsAppService.format_results(candidate, job, screening, questions)

    @staticmethod
    def format_results(candidate, job, screening, questions) -> str:
        text = _format_screening(candidate, job, screening)
        if questions is not None:
            text += "\n\n" + _format_questions(candidate, job, questions)
        elif screening.recommendation == "reject":
            text += "\n\nNo interview questions: the candidate was rejected at screening."
        return text

    @staticmethod
    def is_slow(parsed: ParsedCommand) -> bool:
        return parsed.action == "run"

    @staticmethod
    def uses_whats360() -> bool:
        return bool(settings.WHATS360_TOKEN and settings.WHATS360_INSTANCE_ID)

    # @staticmethod
    # def uses_twilio() -> bool:
    #     return bool(
    #         settings.TWILIO_ACCOUNT_SID
    #         and settings.TWILIO_AUTH_TOKEN
    #         and settings.TWILIO_WHATSAPP_FROM
    #     )

    @staticmethod
    def can_send() -> bool:
        return WhatsAppService.uses_whats360()
        # return WhatsAppService.uses_whats360() or WhatsAppService.uses_twilio()

    @staticmethod
    def send(to: str, text: str) -> None:
        logger.info("Outgoing WhatsApp message | to=%s | text=%r", to, text)
        _send_via_whats360(to, text)

        # from twilio.rest import Client
        #
        # client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)
        # for index, piece in enumerate(split_message(text)):
        #     if index > 0:
        #         time.sleep(3)
        #     client.messages.create(
        #         from_=settings.TWILIO_WHATSAPP_FROM,
        #         to=to,
        #         body=piece,
        #     )


def _format_screening(candidate, job, screening) -> str:
    strengths = ", ".join(screening.strengths) if screening.strengths else "—"
    missing = ", ".join(screening.missing_skills) if screening.missing_skills else "—"

    score = screening.score
    if float(score).is_integer():
        score = int(score)

    return (
        f"*Screening* — {candidate.full_name} / {job.title}\n"
        f"Score: {score}/100\n"
        f"Recommendation: {screening.get_recommendation_display()}\n"
        f"Strengths: {strengths}\n"
        f"Missing skills: {missing}\n"
        f"Summary: {screening.summary or '—'}"
    )


def _format_questions(candidate, job, questions) -> str:

    def block(title, items):
        if not items:
            return f"{title}:\n  —"
        lines = "\n".join(f"  {number}. {q}" for number, q in enumerate(items, start=1))
        return f"{title}:\n{lines}"

    return (
        f"*Interview questions* — {candidate.full_name} / {job.title}\n"
        + block("Technical", questions.technical_questions) + "\n"
        + block("Behavioral", questions.behavioral_questions) + "\n"
        + block("Follow-up", questions.follow_up_questions)
    )


def _to_whats360_jid(to: str) -> str:
    raw = (to or "").strip()
    if raw.lower().startswith("whatsapp:"):
        raw = raw[len("whatsapp:"):]
    if "@" in raw:
        return raw
    digits = "".join(ch for ch in raw if ch.isdigit())
    return f"{digits}@s.whatsapp.net"


def _send_via_whats360(to: str, text: str) -> None:
    import requests

    jid = _to_whats360_jid(to)
    for index, piece in enumerate(split_message(text)):
        if index > 0:
            time.sleep(2)
        response = requests.get(
            settings.WHATS360_API_URL,
            params={
                "token": settings.WHATS360_TOKEN,
                "instance_id": settings.WHATS360_INSTANCE_ID,
                "jid": jid,
                "msg": piece,
            },
            timeout=20,
        )
        response.raise_for_status()
        data = response.json()
        if not data.get("success", True):
            raise RuntimeError(data.get("message") or f"Whats360 send failed: {data}")

