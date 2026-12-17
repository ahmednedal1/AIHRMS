import re
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from core.models import (
    InterviewAnswer,
    InterviewQuestionSet,
    InterviewSession,
    ScreeningResult,
)




class InterviewSessionService:
    @staticmethod
    def normalize_phone(raw: str) -> str:
        text = (raw or "").strip()
        if text.lower().startswith("whatsapp:"):
            text = text[len("whatsapp:"):]
        text = re.sub(r"[\s\-()]+", "", text)
        if not text:
            return ""
        if not text.startswith("+"):
            text = "+" + text
        return text





    @staticmethod
    def send_invite(candidate, job_position, hr_number: str = ""):
        screening = (
            ScreeningResult.objects.filter(candidate=candidate, job_position=job_position)
            .order_by("-generated_at")
            .first()
        )



        if screening is None:
            raise ValueError("Run screening first.")



        if screening.recommendation == ScreeningResult.Recommendation.REJECT:
            raise ValueError(
                f"Cannot send interview: {candidate.full_name} was rejected at screening."
            )





        question_set = (
            InterviewQuestionSet.objects.filter(
                candidate=candidate,
                job_position=job_position,
                screening_result=screening,
            )
            .order_by("-generated_at")
            .first()
        )



        if question_set is None:
            raise ValueError(
                f"No interview questions found for {candidate.full_name} / {job_position.title}."
            )




        candidate_number = InterviewSessionService.normalize_phone(candidate.phone)
        if not candidate_number:
            raise ValueError("Candidate has no phone number.")




        active_exists = InterviewSession.objects.filter(
            candidate=candidate,
            status__in=[
                InterviewSession.Status.INVITED,
                InterviewSession.Status.IN_PROGRESS,
            ],
        ).exists()



        if active_exists:
            raise ValueError(
                f"An interview is already in progress for {candidate.full_name}."
            )



        questions = []
        for category, items in (
            ("technical", question_set.technical_questions or []),
            ("behavioral", question_set.behavioral_questions or []),
            ("follow_up", question_set.follow_up_questions or []),
        ):


            for text in items:
                questions.append({"category": category, "text": text})

        max_questions = getattr(settings, "INTERVIEW_MAX_QUESTIONS", 0) or 0
        if max_questions > 0:
            questions = questions[:max_questions]

        if not questions:
            raise ValueError("Interview question set contains no questions.")




        session = InterviewSession.objects.create(
            candidate=candidate,
            job_position=job_position,
            question_set=question_set,
            screening_result=screening,
            questions=questions,
            current_index=0,
            status=InterviewSession.Status.INVITED,
            candidate_number=candidate_number,
            hr_number=(hr_number or "").strip(),
        )




        invite_text = (
            f"Hi {candidate.full_name}, you've been invited to a short written "
            f"interview for {job_position.title} ({session.total_questions} questions).\n"
            f"Reply START when you're ready."
        )
        return session, invite_text





    @staticmethod
    def find_active_session(from_number: str):
        normalized = InterviewSessionService.normalize_phone(from_number)
        if not normalized:
            return None

        return (
            InterviewSession.objects.filter(
                candidate_number=normalized,
                status__in=[
                    InterviewSession.Status.INVITED,
                    InterviewSession.Status.IN_PROGRESS,
                ],
            )
            .order_by("-created_at")
            .first()
        )

    @staticmethod
    def record_reply(session: InterviewSession, text: str) -> dict:
        message = (text or "").strip()

        with transaction.atomic():
            session = InterviewSession.objects.select_for_update().get(pk=session.pk)

            if session.status == InterviewSession.Status.INVITED:
                if message.upper() == "START":
                    session.status = InterviewSession.Status.IN_PROGRESS
                    session.started_at = timezone.now()
                    session.save(update_fields=["status", "started_at"])
                    return {
                        "reply": InterviewSessionService.format_question(session),
                        "finished": False,
                        "status": session.status,
                    }


                return {
                    "reply": "Reply START when you're ready.",
                    "finished": False,
                    "status": session.status,
                }


            if session.status == InterviewSession.Status.IN_PROGRESS:
                if not message:
                    return {
                        "reply": InterviewSessionService.format_question(session),
                        "finished": False,
                        "status": session.status,
                    }


                current_q = session.questions[session.current_index]
                order = session.current_index + 1


                InterviewAnswer.objects.create(
                    session=session,
                    order=order,
                    category=current_q["category"],
                    question_text=current_q["text"],
                    answer_text=message,
                )


                session.current_index += 1
                is_last = session.current_index >= session.total_questions
                if is_last:
                    session.status = InterviewSession.Status.COMPLETED
                    session.completed_at = timezone.now()
                    session.save(update_fields=["current_index", "status", "completed_at"])
                else:
                    session.save(update_fields=["current_index"])

                if is_last:
                    return {
                        "reply": "Thank you, that's everything. HR will be in touch.",
                        "finished": True,
                        "status": session.status,
                    }


                return {
                    "reply": InterviewSessionService.format_question(session),
                    "finished": False,
                    "status": session.status,
                }


            raise ValueError(f"Interview session is not active (status: {session.status}).")





    @staticmethod
    def evaluate(session: InterviewSession):
        if session.status != InterviewSession.Status.COMPLETED:
            raise ValueError(
                f"Interview session must be completed before evaluation (current status: {session.status})."
            )



        from core.flows.interview_evaluation.flow import InterviewEvaluationFlow

        InterviewEvaluationFlow().kickoff(session_id=session.id)
        session.refresh_from_db()
        return session.evaluation




    @staticmethod
    def format_question(session: InterviewSession) -> str:
        item = session.questions[session.current_index]
        number = session.current_index + 1
        return f"Question {number} of {session.total_questions} ({item['category']}):\n{item['text']}"





    @staticmethod
    def format_evaluation_for_hr(evaluation) -> str:
        session = evaluation.session
        candidate = session.candidate
        job = session.job_position

        screening_score = (
            session.screening_result.score if session.screening_result is not None else "—"
        )

        if isinstance(screening_score, float) and screening_score.is_integer():
            screening_score = int(screening_score)

        interview_score = evaluation.interview_score


        if float(interview_score).is_integer():
            interview_score = int(interview_score)

        final_score = evaluation.final_score


        if float(final_score).is_integer():
            final_score = int(final_score)

        strengths = ", ".join(evaluation.strengths) if evaluation.strengths else "—"
        concerns = ", ".join(evaluation.concerns) if evaluation.concerns else "—"



        return (
            f"*Interview Evaluation* — {candidate.full_name} / {job.title}\n"
            f"Screening score: {screening_score}/100\n"
            f"Interview score: {interview_score}/100\n"
            f"Final score: {final_score}/100\n"
            f"Final recommendation: {evaluation.get_final_recommendation_display()}\n"
            f"Strengths: {strengths}\n"
            f"Concerns: {concerns}\n"
            f"Summary: {evaluation.summary or '—'}"
        )