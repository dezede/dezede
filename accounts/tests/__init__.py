from .register import RegisterTestCase
from .password_reset import PasswordResetSharedEmailTestCase
from .signup_email import SignupTakenEmailTestCase
from .api import UserSerializerTestCase
from .signup_verification import (
    SignupVerificationSentTestCase, HasPermGateTestCase)
from .email_confirm import EmailConfirmLinkTestCase
from .signup_flows import (
    SignupFlowsTestCase, SignupMailTestCase, SignupExamTestCase)
from .mentors import MentorTrustTestCase
from .pages import AllauthPagesTestCase
from .password_reset_flow import PasswordResetFlowTestCase
from .login import LoginTestCase
from .password_change import PasswordChangeTestCase, PasswordSetTestCase
from .login_confirmation_mail import LoginConfirmationMailTestCase
from .wagtail_user_forms import WagtailUserFormsTestCase
from .deletion import PageOwnerDeletionTestCase
from .login_taken_email import LoginTakenEmailTestCase
