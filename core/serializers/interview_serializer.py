from rest_framework import serializers

from core.models import AnswerEvaluation, InterviewAnswer, InterviewSession


class InterviewAnswerSerializer(serializers.ModelSerializer):
    class Meta:
        model = InterviewAnswer
        fields = [
            "order",
            "category",
            "question_text",
            "answer_text",
            "answered_at",
        ]
        read_only_fields = fields


class AnswerEvaluationSerializer(serializers.ModelSerializer):
    final_recommendation_display = serializers.CharField(
        source="get_final_recommendation_display", read_only=True
    )

    class Meta:
        model = AnswerEvaluation
        fields = [
            "id",
            "session",
            "per_answer",
            "interview_score",
            "final_score",
            "strengths",
            "concerns",
            "final_recommendation",
            "final_recommendation_display",
            "summary",
            "raw_report",
            "generated_at",
        ]
        read_only_fields = fields


class InterviewSessionSerializer(serializers.ModelSerializer):
    total_questions = serializers.IntegerField(read_only=True)
    answers = InterviewAnswerSerializer(many=True, read_only=True)
    evaluation = AnswerEvaluationSerializer(read_only=True)

    class Meta:
        model = InterviewSession
        fields = [
            "id",
            "candidate",
            "job_position",
            "question_set",
            "screening_result",
            "questions",
            "total_questions",
            "current_index",
            "status",
            "candidate_number",
            "hr_number",
            "created_at",
            "started_at",
            "completed_at",
            "answers",
            "evaluation",
        ]
        read_only_fields = fields


class SendInterviewSerializer(serializers.Serializer):
    candidate_id = serializers.IntegerField()
    job_position_id = serializers.IntegerField()
    hr_number = serializers.CharField(required=False, allow_blank=True, default="")


class RecordAnswerSerializer(serializers.Serializer):
    text = serializers.CharField(allow_blank=True)
