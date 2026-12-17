import logging

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import Candidate, InterviewSession, JobPosition
from core.serializers import (
    AnswerEvaluationSerializer,
    InterviewSessionSerializer,
    RecordAnswerSerializer,
    SendInterviewSerializer,
)
from core.services.interview_session_service import InterviewSessionService
from core.services.whatsapp import WhatsAppService

logger = logging.getLogger(__name__)


class SendInterviewView(APIView):
    def post(self, request):
        serializer = SendInterviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        candidate = get_object_or_404(Candidate, pk=serializer.validated_data["candidate_id"])
        job = get_object_or_404(JobPosition, pk=serializer.validated_data["job_position_id"])

        try:
            session, invite_text = InterviewSessionService.send_invite(
                candidate,
                job,
                hr_number=serializer.validated_data.get("hr_number", ""),
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.exception("Failed to create interview session")
            return Response({"detail": str(exc)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        data = {
            "session": InterviewSessionSerializer(session).data,
            "invite_text": invite_text,
        }

        if WhatsAppService.can_send():
            try:
                WhatsAppService.send("whatsapp:" + session.candidate_number, invite_text)
            except Exception as exc:
                logger.warning("WhatsApp invite send failed: %s", exc)
                data["warning"] = f"Invite not delivered: {exc}"
        else:
            data["warning"] = "WhatsApp is not configured; invite was not delivered."

        return Response(data, status=status.HTTP_201_CREATED)


class InterviewSessionDetailView(APIView):
    def get(self, request, pk):
        session = get_object_or_404(
            InterviewSession.objects.select_related(
                "candidate", "job_position", "question_set", "screening_result"
            ).prefetch_related("answers"),
            pk=pk,
        )
        return Response(InterviewSessionSerializer(session).data, status=status.HTTP_200_OK)


class RecordAnswerView(APIView):
    def post(self, request, pk):
        session = get_object_or_404(InterviewSession, pk=pk)
        serializer = RecordAnswerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            result = InterviewSessionService.record_reply(
                session, serializer.validated_data["text"]
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.exception("Failed to record interview answer")
            return Response({"detail": str(exc)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(
            {
                "reply": result["reply"],
                "finished": result["finished"],
                "status": result["status"],
            },
            status=status.HTTP_200_OK,
        )

class EvaluateInterviewView(APIView):
    def post(self, request, pk):
        session = get_object_or_404(InterviewSession, pk=pk)

        try:
            evaluation = InterviewSessionService.evaluate(session)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.exception("Failed to evaluate interview session")
            return Response({"detail": str(exc)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(
            AnswerEvaluationSerializer(evaluation).data,
            status=status.HTTP_201_CREATED,
        )
