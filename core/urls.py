from django.urls import path

from core import views
from core.views import (
    EvaluateInterviewView,
    InterviewSessionDetailView,
    RecordAnswerView,
    SendInterviewView,
    TwilioWhatsAppWebhookView,
)


urlpatterns = [
    path("departments/", views.create_department, name="create-department"),
    path("job-positions/", views.create_job_position, name="create-job-position"),
    path("candidates/", views.create_candidate, name="create-candidate"),
    path("resumes/", views.upload_resume, name="upload-resume"),
    path(
        "screening-results/<int:pk>/",
        views.get_screening_result,
        name="view-screening-result",
    ),
    path(
        "interview-question-sets/<int:pk>/",
        views.get_interview_question_set,
        name="view-interview-questions",
    ),
    path(
        "whatsapp/webhook/",
        TwilioWhatsAppWebhookView.as_view(),
        name="whatsapp-webhook",
    ),
    path("interviews/send/", SendInterviewView.as_view(), name="send-interview"),
    path(
        "interviews/<int:pk>/",
        InterviewSessionDetailView.as_view(),
        name="interview-session-detail",
    ),
    path(
        "interviews/<int:pk>/answer/",
        RecordAnswerView.as_view(),
        name="record-interview-answer",
    ),
    path(
        "interviews/<int:pk>/evaluate/",
        EvaluateInterviewView.as_view(),
        name="evaluate-interview",
    ),
]
