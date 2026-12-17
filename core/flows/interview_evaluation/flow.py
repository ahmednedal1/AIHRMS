import json
import logging

from crewai.flow import Flow, start

from core.crews import AnswerEvaluationCrew
from core.models import AnswerEvaluation, InterviewSession
from core.utils import parse_json_output

from .schema import InterviewEvaluationState

logger = logging.getLogger(__name__)

VALID_FINAL_RECOMMENDATIONS = {"hire", "hold", "reject"}


class InterviewEvaluationFlow(Flow[InterviewEvaluationState]):

    @start()
    async def evaluate_answers(self):
        result = await (
            AnswerEvaluationCrew().crew().kickoff_async(
                inputs={
                    "job_title": self.state.job_title,
                    "job_description": self.state.job_description,
                    "required_skills": self.state.required_skills,
                    "screening_report": self.state.screening_report,
                    "qa_pairs": self.state.qa_pairs,
                }
            )
        )
        try:
            parsed = parse_json_output(result.raw)
            if not isinstance(parsed, dict):
                raise ValueError("Evaluation output is not a JSON object")
            self.state.evaluation_output = parsed

        except (json.JSONDecodeError, ValueError):
            logger.exception("Invalid JSON returned by answer evaluator agent")
            self.state.evaluation_output = {
                "error": "Invalid JSON returned by answer evaluator agent"
            }
        return self.state.evaluation_output

    def _persist(self, session: InterviewSession) -> AnswerEvaluation:
        report = self.state.evaluation_output or {}
        if not isinstance(report, dict) or "error" in report or "interview_score" not in report:
            error_msg = (
                report.get("error", "Invalid JSON returned by answer evaluator agent")
                if isinstance(report, dict)
                else "Invalid JSON returned by answer evaluator agent"
            )
            raise ValueError(error_msg)

        try:
            interview_score = float(report.get("interview_score", 0) or 0)

        except (TypeError, ValueError):
            interview_score = 0.0
        interview_score = max(0.0, min(100.0, interview_score))

        if session.screening_result is not None:
            screening_score = float(session.screening_result.score)
            final_score = round(0.4 * screening_score + 0.6 * interview_score, 1)

        else:
            final_score = round(interview_score, 1)

        recommendation = str(report.get("recommendation", "hold")).lower().strip()
        if recommendation not in VALID_FINAL_RECOMMENDATIONS:
            recommendation = AnswerEvaluation.FinalRecommendation.HOLD

        evaluation = AnswerEvaluation.objects.create(
            session=session,
            per_answer=report.get("answers", []),
            interview_score=interview_score,
            final_score=final_score,
            strengths=report.get("strengths", []),
            concerns=report.get("concerns", []),
            final_recommendation=recommendation,
            summary=report.get("summary", ""),
            raw_report=report,
        )

        session.status = InterviewSession.Status.EVALUATED
        session.save(update_fields=["status"])
        return evaluation

    def kickoff(self, session_id: int) -> AnswerEvaluation:
        session = InterviewSession.objects.select_related(
            "job_position", "screening_result"
        ).get(pk=session_id)

        job = session.job_position
        screening_raw = (
            session.screening_result.raw_report
            if session.screening_result is not None
            else {}
        )

        qa_blocks = []
        for ans in session.answers.all():
            qa_blocks.append(
                f"Q{ans.order} ({ans.category}): {ans.question_text}\n"
                f"A{ans.order}: {ans.answer_text}"
            )

        self.state.session_id = session.id
        self.state.job_title = job.title
        self.state.job_description = job.description
        self.state.required_skills = ", ".join(job.required_skills or [])
        self.state.screening_report = json.dumps(screening_raw)
        self.state.qa_pairs = "\n\n".join(qa_blocks)

        super().kickoff()
        return self._persist(session)
