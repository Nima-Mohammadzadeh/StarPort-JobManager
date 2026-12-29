"""
mailer.py: sends email from the account in config.ini, [email]
==============================================================
The password is only in config.ini on the host PC. It is never put in the database or shown on a screen.
"""
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

import config
from safe import PlainError

TIMEOUT = 20


class MailError(PlainError):
    """The email did not go out. Its text is for the person."""


def address():
    """The address emails come from, or "" when no account is set."""
    a = config.email_account()
    return a["address"] if a["address"] and a["password"] else ""


def send(to, subject, body, pdf=None):
    """to: "a@x.com; b@x.com". pdf: (file name, bytes) to attach. Returns the addresses the server refused."""
    a = config.email_account()
    if not (a["address"] and a["password"]):
        raise MailError("No email account is set. Add it to config.ini on the host PC, under [email].")
    if not to:
        raise MailError("No addresses are set. Add them in Settings, Shared settings.")
    m = EmailMessage()
    try:
        m["From"], m["To"], m["Subject"] = a["address"], to.replace(";", ","), subject
    except ValueError:
        raise MailError("The subject has to be on one line.")
    m["Date"], m["Message-ID"] = formatdate(localtime=True), make_msgid(domain=a["address"].split("@")[-1])
    m.set_content(body)
    if pdf:
        m.add_attachment(pdf[1], maintype="application", subtype="pdf", filename=pdf[0])
    try:
        with smtplib.SMTP(a["host"], a["port"], timeout=TIMEOUT) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(a["address"], a["password"])
            refused = s.send_message(m)
    except smtplib.SMTPAuthenticationError:
        raise MailError("The email account refused the sign-in. Check the address and app password in config.ini on the host PC.")
    except smtplib.SMTPRecipientsRefused:
        raise MailError("The mail server refused the addresses. Check them in Settings, Shared settings.")
    except (smtplib.SMTPException, OSError) as e:
        print(f"  [EMAIL] not sent: {type(e).__name__}: {e}")
        raise MailError("The mail server could not be reached, so the email was not sent. Check the internet connection on the host PC.")
    if refused:                                  # the others have it, so this is not a failure to try again
        print(f"  [EMAIL] refused for: {', '.join(refused)}")
    return list(refused)
