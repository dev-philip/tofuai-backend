# app/models/__init__.py
# from .students import Student
from .user import User

from .case_event import CaseEvent, Attachment  # ensure these import the classes
from .tasks import Task, ActionAudit
from .evidence import EvidenceItem
from .records import RecordsRequest
# etc...
