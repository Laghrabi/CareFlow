from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import get_object_or_404
from .models import  Comment, Notification
from .serializers import CommentSerializer, NotificationSerializer
from rest_framework import status
from workflow.models import Case, Task
from accounts.permissions import IsApprovedUser, can_view_case_comments, can_create_comment, is_active_approved_user
from django.db import transaction
from .services.events import handle_event


class CaseCommentsAPIView(APIView):
    permission_classes = [IsAuthenticated, IsApprovedUser]

    def get(self, request, case_id):
        case = get_object_or_404(Case, id=case_id)
        if not can_view_case_comments(request.user, case):
            return Response({"detail": "Permission denied."},status=403)
        comments = Comment.objects.filter(case=case)
        data = CommentSerializer(comments, many=True)
        return Response({"comments": data.data} )

    @transaction.atomic
    def post(self, request, case_id):
        case = get_object_or_404(Case.objects.select_for_update(),id=case_id)
        if not can_create_comment(request.user, case):
            return Response({"detail": "Permission denied."},status=403)
        
        serializer = CommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        comment = serializer.save(author=request.user, case=case)

        recipients = {case.created_by}
        active_tasks = case.tasks.filter(status__in=Task.ACTIVE_STATUSES).select_related("current_assignee")
        for task in active_tasks:
            recipients.add(task.current_assignee)
        recipients.discard(request.user)
        for target in recipients:
            if target is None or not is_active_approved_user(target):
                continue
            handle_event(
                event_type="comment.created",
                recipient=target,
                case_id=case.id
            )
        return Response(CommentSerializer(comment).data,status=status.HTTP_201_CREATED)

class NotificationListAPIView(APIView):
    permission_classes = [IsAuthenticated, IsApprovedUser]
    
    def get(self, request):
        notification = Notification.objects.filter(recipient=request.user).order_by("-created_at", "-pk")
        data = NotificationSerializer(notification, many=True)
        return Response({"notifications" : data.data})


class NotificationReadAPIView(APIView):
    permission_classes = [IsAuthenticated, IsApprovedUser]
    
    def patch(self, request, notification_id):
        notification = get_object_or_404(Notification, id=notification_id, recipient=request.user)
        notification.is_read = True
        notification.save(update_fields=["is_read"])
        return Response(NotificationSerializer(notification).data, status=status.HTTP_200_OK)