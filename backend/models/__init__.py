"""Import every model so SQLAlchemy / Flask-Migrate can see all tables."""
from .user import User, UserProfile, LoginHistory, AdminActivityLog          # noqa: F401
from .session import UserSession                                             # noqa: F401
from .behavioral_record import BehavioralRecord                              # noqa: F401
from .security_event import SecurityEvent                                    # noqa: F401
from .verification import VerificationRecord                                 # noqa: F401
from .transaction import Account, Transaction                                # noqa: F401
from .banking import Beneficiary, Card, Budget, SavingsGoal, Notification, Complaint  # noqa: F401
from .privacy import BehaviorConsent, BehaviorDeletionRequest, PasswordReset  # noqa: F401
