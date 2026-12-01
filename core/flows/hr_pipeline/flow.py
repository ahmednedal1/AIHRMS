import json

from crewai.flow import Flow, listen, start

from core.crews import InterviewQuestionCrew, ResumeScreeningCrew
from core.models import (
    Candidate,
    InterviewQuestionSet,
    JobPosition,
    Resume,
    ScreeningResult,
)
from core.services import ResumeParser
from core.utils import parse_json_output

from .schema import HRPipelineState


class HrPipelineFlow(Flow[HRPipelineState]):

    @start()
    async def screen_resume(self):
        result = await (
            ResumeScreeningCrew().crew().kickoff_async(
                inputs={
                    "candidate_resume": self.state.candidate_resume,
                    "job_title": self.state.job_title,
                    "job_description": self.state.job_description,
                    "required_skills": self.state.required_skills,
                }
            )
        )
        try:
            self.state.screening_output = parse_json_output(result.raw)
        except json.JSONDecodeError:
            self.state.screening_output = {"error": "Invalid JSON"}
        return self.state.screening_output

    @listen(screen_resume)
    async def generate_questions(self):
        result = await (
            InterviewQuestionCrew().crew().kickoff_async(
                inputs={
                    "candidate_resume": self.state.candidate_resume,
                    "job_title": self.state.job_title,
                    "job_description": self.state.job_description,
                    "screening_report": json.dumps(self.state.screening_output),
                }
            )
        )
        try:
            self.state.interview_output = parse_json_output(result.raw)
        except json.JSONDecodeError:
            self.state.interview_output = {"error": "Invalid JSON"}
        return self.state.interview_output

    @listen(generate_questions)
    def combine_result(self):
        self.state.final_output = {
            "candidate_id": self.state.candidate_id,
            "job_position_id": self.state.job_position_id,
            "screening_output": self.state.screening_output,
            "interview_output": self.state.interview_output,
        }
        return self.state.final_output

    @staticmethod
    def _load_inputs_from_db(candidate_id, job_position_id):
        candidate = Candidate.objects.get(pk=candidate_id)
        job_position = JobPosition.objects.get(pk=job_position_id)
        resume = (
            Resume.objects.filter(candidate=candidate)
            .order_by("-uploaded_at")
            .first()
        )
        if resume is None:
            raise ValueError(f"Candidate {candidate.full_name} has no uploaded resume.")
        resume_text = ResumeParser.extract_text(resume.file)
        if not resume_text:
            raise ValueError(
                f"Uploaded resume of {candidate.full_name} appears to be empty."
            )

        return candidate, resume_text, job_position

    def _persist_results(self, candidate, job_position):
        report = self.state.screening_output or {}
        recommendation = str(report.get("recommendation", "hold")).lower()
        valid_choices = {choice for choice, _ in ScreeningResult.Recommendation.choices}
        if recommendation not in valid_choices:
            recommendation = ScreeningResult.Recommendation.HOLD

        try:
            score = float(report.get("score", 0) or 0)
        except (TypeError, ValueError):
            score = 0.0
        score = max(0.0, min(100.0, score))

        screening_result = ScreeningResult.objects.create(
            candidate=candidate,
            job_position=job_position,
            score=score,
            strengths=report.get("strengths") or [],
            missing_skills=report.get("missing_skills") or [],
            recommendation=recommendation,
            summary=report.get("summary") or "",
            raw_report=report,
        )

        questions = self.state.interview_output or {}
        question_set = None
        if questions and "error" not in questions:
            question_set = InterviewQuestionSet.objects.create(
                candidate=candidate,
                job_position=job_position,
                screening_result=screening_result,
                technical_questions=questions.get("technical_questions") or [],
                behavioral_questions=questions.get("behavioral_questions") or [],
                follow_up_questions=questions.get("follow_up_questions") or [],
            )

        self.state.final_output["screening_result_id"] = screening_result.id
        self.state.final_output["interview_question_set_id"] = (
            question_set.id if question_set else None
        )
        return screening_result, question_set

    def kickoff(
        self,
        candidate_id=None,
        job_position_id=None,
        candidate_resume="",
        job_title="",
        job_description="",
        required_skills="",
        persist=None,
    ):
        candidate = job_position = None

        if candidate_id is not None and job_position_id is not None:
            candidate, resume_text, job_position = self._load_inputs_from_db(
                candidate_id, job_position_id
            )
            self.state.candidate_id = candidate.id
            self.state.job_position_id = job_position.id
            self.state.candidate_resume = resume_text
            self.state.job_title = job_position.title
            self.state.job_description = job_position.description
            self.state.required_skills = ", ".join(job_position.required_skills or [])

            if persist is None:
                persist = True
        else:
            self.state.candidate_resume = candidate_resume
            self.state.job_title = job_title
            self.state.job_description = job_description
            self.state.required_skills = required_skills
            persist = False

        super().kickoff()

        if persist and candidate is not None and job_position is not None:
            self._persist_results(candidate, job_position)

        return self.state.final_output
