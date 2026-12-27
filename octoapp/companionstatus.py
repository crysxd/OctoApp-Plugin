import threading
import time
from typing import Any, Callable, Dict, Optional


# An error the companion can report to the mobile app via its public presence record.
#
# IMPORTANT: The presence record is NOT encrypted. It can't be, because one of the errors we need to report is that
# the encryption key doesn't match. Thus the message must be a fixed text and must never contain access codes, IPs,
# serial numbers or exception messages.
class CompanionError:

    # The printer rejected our credentials.
    CodeAuthFailed = "auth_failed"
    # The Bambu Cloud rejected our credentials.
    CodeCloudAuthFailed = "cloud_auth_failed"
    # There's nothing answering at the configured IP.
    CodePrinterUnreachable = "printer_unreachable"
    # The printer doesn't accept another connection.
    CodeTooManyClients = "too_many_clients"
    # Apps are registered, but we can't decrypt any of the registrations.
    CodeRegistrationUnreadable = "registration_unreadable"

    # The app translates the codes it knows and shows the message for all others. This means new codes can be added
    # here at any time, but the message must be good enough to be shown to the user.
    _Messages = {
        CodeAuthFailed: "Companion can't log in to your printer. Check the access code and serial number in the Companion's configuration.",
        CodeCloudAuthFailed: "Companion can't log in to Bambu Cloud. Check the account details in the Companion's configuration.",
        CodePrinterUnreachable: "Companion can't reach your printer. Check the printer's IP address in the Companion's configuration.",
        CodeTooManyClients: "Companion can't connect because too many devices are connected to your printer.",
        CodeRegistrationUnreadable: "Companion can't read this app's registration. Check the access code in the Companion's configuration.",
    }

    def __init__(self, code:str) -> None:
        self.Code = code
        self.Message = CompanionError._Messages[code]

    def ToDict(self) -> Dict[str, Any]:
        return { "code": self.Code, "message": self.Message }


# Collects the problems which stop the companion from sending notifications.
# Used by the companions that announce their presence in Firebase (Bambu Lab and Elegoo).
class CompanionStatus:

    # The same problem must happen this many times in a row before it's reported, so a hiccup isn't.
    MinConsecutiveFailures = 2
    # An unreachable printer must also be unreachable for this long, the network might still be starting.
    MinUnreachableSec = 60.0

    _Instance:Optional["CompanionStatus"] = None
    _InstanceLock = threading.Lock()


    @staticmethod
    def Get() -> "CompanionStatus":
        with CompanionStatus._InstanceLock:
            if CompanionStatus._Instance is None:
                CompanionStatus._Instance = CompanionStatus()
            return CompanionStatus._Instance


    def __init__(self) -> None:
        self._Lock = threading.Lock()
        self._ConnectionError:Optional[CompanionError] = None
        self._RegistrationError:Optional[CompanionError] = None
        self._HasBeenConnected = False
        self._FailureCode:Optional[str] = None
        self._FailureCount = 0
        self._FailureSinceSec = 0.0
        self._ChangeListener:Optional[Callable[[], None]] = None


    # Sets the function called when the error or the printer id might have changed. It must not block.
    def SetChangeListener(self, listener:Callable[[], None]) -> None:
        self._ChangeListener = listener


    # Returns the most important error or None if everything is fine.
    def GetError(self) -> Optional[CompanionError]:
        with self._Lock:
            return self._ConnectionError or self._RegistrationError


    # Call when the connection is fully established and authorized.
    def OnPrinterConnected(self) -> None:
        with self._Lock:
            self._HasBeenConnected = True
            self._FailureCode = None
            self._FailureCount = 0
            changed = self._ConnectionError is not None
            self._ConnectionError = None
        self._NotifyIfChanged(changed)


    # Call every time a connection attempt failed.
    # Set isGuess if the printer didn't tell us the reason. Guesses are ignored if we were connected before, as the config
    # is fine then and the printer is most likely restarting or turned off.
    def OnPrinterConnectionFailed(self, code:str, isGuess:bool=False) -> None:
        with self._Lock:
            if isGuess and self._HasBeenConnected:
                return

            now = time.monotonic()
            if self._FailureCode != code:
                self._FailureCode = code
                self._FailureCount = 0
                self._FailureSinceSec = now
            self._FailureCount += 1

            if self._FailureCount < CompanionStatus.MinConsecutiveFailures:
                return

            if code == CompanionError.CodePrinterUnreachable:
                if now - self._FailureSinceSec < CompanionStatus.MinUnreachableSec:
                    return
                # The printer answered before and told us what's wrong. This is still wrong if it's turned off now.
                if self._ConnectionError is not None:
                    return

            changed = self._ConnectionError is None or self._ConnectionError.Code != code
            self._ConnectionError = CompanionError(code)
        self._NotifyIfChanged(changed)


    # Call every time the registered apps were loaded.
    def OnRegistrationsLoaded(self, total:int, unreadable:int) -> None:
        with self._Lock:
            # A single unreadable registration can be a leftover, but if we can't read any our key is wrong.
            hasError = total > 0 and unreadable == total
            changed = hasError != (self._RegistrationError is not None)
            self._RegistrationError = CompanionError(CompanionError.CodeRegistrationUnreadable) if hasError else None
        self._NotifyIfChanged(changed)


    # Call if the id used to identify the printer changed while the companion is running.
    def OnPrinterIdChanged(self) -> None:
        self._NotifyIfChanged(True)


    def _NotifyIfChanged(self, changed:bool) -> None:
        listener = self._ChangeListener
        if changed and listener is not None:
            listener()
