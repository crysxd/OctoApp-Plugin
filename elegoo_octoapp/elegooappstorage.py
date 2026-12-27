from typing import Optional, Tuple

from octoapp.logging import LoggerLike
from octoapp.firebaseappstorage import FirebaseIdentityProvider
from octoapp.firebaseappstorage import PrinterIdUnavailableException
from octoapp.firebaseappstorage import sha256_urlsafe_base64, pbkdf2_key

from linux_host.config import Config

from .elegooclient import ElegooClient


# Derives the Firebase identity from the Elegoo mainboard id and MAC. Both values
# are readable by the mobile app locally, so it can compute the same id and key.
class ElegooFirebaseIdentity(FirebaseIdentityProvider):

    def __init__(self, logger: LoggerLike, config: Config):
        self.Logger = logger
        self.Config = config

    def GetPrinterId(self) -> str:
        mainboardId, mainboardMac = self._GetIdBaseValues()
        plainId = f"printer:{mainboardId}/{mainboardMac}"
        printerId = sha256_urlsafe_base64(plainId.encode())
        self._RememberPrinterId(self.Config.GetStr(Config.SectionElegoo, Config.ElegooMainboardMac, None), mainboardMac, printerId)
        return printerId

    # We only know the values the id is made of while the printer is connected. Remember the id, so we can tell the app
    # why we can't connect. It's stored with the configured MAC address, so it's not used if the config is changed to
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
            configured = self.Config.GetStr(Config.SectionElegoo, Config.ElegooMainboardMac, None)
            remembered = self.Config.GetStr(Config.SectionElegoo, Config.ElegooLastFirebasePrinterId, None)
            if configured is not None and remembered is not None and remembered.startswith(f"{configured}/"):
                return remembered[len(configured) + 1:]
            raise

    def GetEncryptionKey(self) -> str:
        mainboardId, mainboardMac = self._GetIdBaseValues()
        return pbkdf2_key(mainboardId, mainboardMac)

    def _GetIdBaseValues(self) -> Tuple[str, str]:
        attributes = ElegooClient.Get().GetAttributes()
        if attributes is None or attributes.MainboardId is None or attributes.MainboardMac is None:
            raise PrinterIdUnavailableException("Failed to get attributes from Elegoo Client.")
        return (attributes.MainboardId, attributes.MainboardMac)
