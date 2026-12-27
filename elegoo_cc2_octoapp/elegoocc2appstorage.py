from typing import Optional, Tuple

from octoapp.logging import LoggerLike
from octoapp.firebaseappstorage import FirebaseIdentityProvider
from octoapp.firebaseappstorage import PrinterIdUnavailableException
from octoapp.firebaseappstorage import sha256_urlsafe_base64, pbkdf2_key

from linux_host.config import Config

from .elegoocc2client import ElegooCc2Client


# Derives the Firebase identity from the CC2 serial number and MAC (falling back to
# IP, then a fixed salt). These values are readable by the mobile app locally, so it
# can compute the same id and key. Must stay in sync with the app's CC2 derivation.
class ElegooCc2FirebaseIdentity(FirebaseIdentityProvider):

    def __init__(self, logger: LoggerLike, config: Config):
        self.Logger = logger
        self.Config = config

    def GetPrinterId(self) -> str:
        sn, second = self._GetIdBaseValues()
        plainId = f"printer:{sn}/{second}"
        printerId = sha256_urlsafe_base64(plainId.encode())
        self._RememberPrinterId(self.Config.GetStr(Config.SectionElegoo, Config.ElegooCc2PrinterSn, None), sn, printerId)
        return printerId

    # We only know the values the id is made of while the printer is connected. Remember the id, so we can tell the app
    # why we can't connect. It's stored with the configured serial number, so it's not used if the config is changed to
    # a different printer.
    def _RememberPrinterId(self, configured: Optional[str], actual: str, printerId: str) -> None:
        if configured != actual:
            return
        value = f"{actual}/{printerId}"
        if self.Config.GetStr(Config.SectionElegoo, Config.ElegooLastFirebasePrinterId, None) != value:
            self.Config.SetStr(Config.SectionElegoo, Config.ElegooLastFirebasePrinterId, value)

    def GetPrinterIdForErrorReport(self) -> str:
        try:
            return self.GetPrinterId()
        except PrinterIdUnavailableException:
            configured = self.Config.GetStr(Config.SectionElegoo, Config.ElegooCc2PrinterSn, None)
            remembered = self.Config.GetStr(Config.SectionElegoo, Config.ElegooLastFirebasePrinterId, None)
            if configured is not None and remembered is not None and remembered.startswith(f"{configured}/"):
                return remembered[len(configured) + 1:]
            raise

    def GetEncryptionKey(self) -> str:
        sn, second = self._GetIdBaseValues()
        return pbkdf2_key(sn, second)

    def _GetIdBaseValues(self) -> Tuple[str, str]:
        attributes = ElegooCc2Client.Get().GetAttributes()
        if attributes is None or attributes.SerialNumber is None:
            raise PrinterIdUnavailableException("Failed to get attributes from Elegoo CC2 Client.")
        second = attributes.Mac or attributes.Ip or "salt_octoapp"
        return (attributes.SerialNumber, second)
