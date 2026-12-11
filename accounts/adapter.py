from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.utils import has_verified_email, send_email_confirmation
from django.utils.timezone import now

from examens.models import TakenExam


class HierarchicUserAdapter(DefaultAccountAdapter):
    def save_user(self, request, user, form, commit=True):
        data = form.cleaned_data
        user.first_name = data['first_name']
        user.last_name = data['last_name']
        user.mentor = data['mentor']
        user.willing_to_be_mentor = data['willing_to_be_mentor']
        user.is_active = False
        user.last_login = now()

        user = super(HierarchicUserAdapter,
                     self).save_user(request, user, form, commit=commit)

        user.groups.add(*data['groups'])

        # This links the exam to that new user.
        exam = TakenExam.objects.get_for_request(request)
        exam.user = user
        exam.session = None
        exam.save()

        return user

    def pre_login(self, request, user, *, email_verification, signal_kwargs,
                  email, signup, redirect_url):
        # allauth rejects inactive users before sending the confirmation
        # mail, but confirming the e-mail is what activates our users.
        if signup and not user.is_active and not has_verified_email(
                user, email):
            send_email_confirmation(request, user, signup=True, email=email)
            return self.respond_email_verification_sent(request, user)
        return super().pre_login(
            request, user, email_verification=email_verification,
            signal_kwargs=signal_kwargs, email=email, signup=signup,
            redirect_url=redirect_url)

    def confirm_email(self, request, email_address):
        super(HierarchicUserAdapter, self).confirm_email(request,
                                                         email_address)
        email_address.user.is_active = True
        email_address.user.save()
