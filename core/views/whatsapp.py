import json
import logging
import threading

from django.db import close_old_connections
from django.http import HttpResponse, JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from core.models import InterviewSession
from core.services.interview_session_service import InterviewSessionService
from core.services.whatsapp import WhatsAppService
# from core.services.whatsapp import split_message


logger = logging.getLogger(__name__)


# def build_twiml_reply(text: str) -> HttpResponse:
#     from twilio.twiml.messaging_response import MessagingResponse
#
#     response = MessagingResponse()
#     for piece in split_message(text):
#         response.message(piece)
#     return HttpResponse(str(response), content_type="application/xml")


def send_whats360_reply(to_number: str, text: str) -> JsonResponse:
    if WhatsAppService.can_send():
        try:
            WhatsAppService.send(to_number, text)
        except Exception:
            logger.exception("Whats360 reply failed for %s", to_number)
    return JsonResponse({"status": "success"})


def phone_from_jid(jid: str) -> str:
    raw = (jid or "").strip()
    if "@" in raw:
        raw = raw.split("@", 1)[0]
    digits = "".join(ch for ch in raw if ch.isdigit())
    return f"+{digits}" if digits else ""


def parse_whats360_payload(payload: dict):
    event = str(payload.get("event") or "").lower().strip()
    if event and event != "message_incoming":
        return None

    message = payload.get("message")
    if not isinstance(message, dict):
        return None

    if message.get("is_from_me") or message.get("is_group"):
        return None

    chat_jid = str(message.get("chat_jid") or "").strip()
    if not chat_jid or chat_jid.endswith("@g.us"):
        return None

    from_number = phone_from_jid(chat_jid)
    if not from_number:
        return None

    message_text = str(message.get("content") or "")
    return from_number, chat_jid, message_text


def run_pipeline_in_background(to_number: str, parsed) -> None:
    close_old_connections()
    try:
        reply_text = WhatsAppService.handle(parsed, to_number)
        WhatsAppService.send(to_number, reply_text)
    except Exception:
        logger.exception("Background WhatsApp job failed")
        WhatsAppService.send(
            to_number,
            "⚠️ Sorry, the screening job failed. Please try again.",
        )
    finally:
        close_old_connections()


def run_evaluation_in_background(session_id: int) -> None:
    close_old_connections()
    session = None
    try:
        session = (
            InterviewSession.objects.select_related(
                "candidate", "job_position", "screening_result"
            ).get(pk=session_id)
        )
        evaluation = InterviewSessionService.evaluate(session)
        if session.hr_number:
            WhatsAppService.send(
                session.hr_number,
                InterviewSessionService.format_evaluation_for_hr(evaluation),
            )
    except Exception:
        logger.exception("Background interview evaluation failed for session %s", session_id)
        if session is not None and session.hr_number:
            WhatsAppService.send(
                session.hr_number,
                f"Evaluation failed for {session.candidate.full_name}.",
            )
    finally:
        close_old_connections()


@method_decorator(csrf_exempt, name="dispatch")
class TwilioWhatsAppWebhookView(View):

    def get(self, request, *args, **kwargs):
        return HttpResponse("WhatsApp webhook is live.")

    def post(self, request, *args, **kwargs):
        reply_to = ""
        try:
            try:
                payload = json.loads(request.body.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                return JsonResponse({"status": "error", "detail": "Invalid JSON"}, status=400)

            parsed_event = parse_whats360_payload(payload)
            if parsed_event is None:
                return JsonResponse({"status": "success"})

            from_number, reply_to, message_text = parsed_event
            logger.info("Incoming WhatsApp message | from=%s | text=%r", from_number, message_text)

            def reply(text: str) -> HttpResponse:
                return send_whats360_reply(reply_to, text)

            session = InterviewSessionService.find_active_session(from_number)
            if session is not None:
                result = InterviewSessionService.record_reply(session, message_text)
                response = reply(result["reply"])
                if result["finished"] and WhatsAppService.can_send():
                    threading.Thread(
                        target=run_evaluation_in_background,
                        args=(session.id,),
                        daemon=True,
                    ).start()
                return response

            parsed = WhatsAppService.parse(message_text)

            can_reply_later = WhatsAppService.can_send() and reply_to
            if WhatsAppService.is_slow(parsed) and can_reply_later:
                response = reply(
                    "⏳ Screening started. I'll send the report and interview "
                    "questions here in a moment."
                )
                threading.Thread(
                    target=run_pipeline_in_background,
                    args=(reply_to, parsed),
                    daemon=True,
                ).start()
                return response

            reply_text = WhatsAppService.handle(parsed, from_number)
            return reply(reply_text)
        except Exception:
            logger.exception("Unhandled error in WhatsApp webhook")
            if reply_to:
                return send_whats360_reply(
                    reply_to,
                    "⚠️ Something went wrong. Please try again.",
                )
            return JsonResponse({"status": "error"}, status=200)