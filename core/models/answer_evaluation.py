from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from .interview_session import InterviewSession

class AnswerEvaluation(models.Model):
    class FinalRecommendation(models.TextChoices):
        HIRE = "hire", "Hire"
        HOLD = "hold", "Hold"
        REJECT = "reject", "Reject"



    session = models.OneToOneField(
        InterviewSession,
        on_delete=models.CASCADE,
        related_name="evaluation",
    )


    per_answer = models.JSONField(default=list, blank=True)
    interview_score = models.FloatField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )



    final_score = models.FloatField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )




    strengths = models.JSONField(default=list, blank=True)
    concerns = models.JSONField(default=list, blank=True)
    final_recommendation = models.CharField(
        max_length=20,
        choices=FinalRecommendation.choices,
        default=FinalRecommendation.HOLD,
    )




    summary = models.TextField(blank=True)
    raw_report = models.JSONField(default=dict, blank=True)
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "answer_evaluations"
        ordering = ["-generated_at"]



    def __str__(self) -> str:
        return f"Evaluation: {self.session.candidate.full_name} ({self.final_score}/100 - {self.final_recommendation})"