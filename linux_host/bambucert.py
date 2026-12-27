import re
import ssl
from typing import Any, List, Optional, Tuple


# Bambu Lab printers use their serial number as common name of the TLS certificate for local connections.
# This is the only place the serial number can be read from without already knowing it, all MQTT topics include it.
class BambuCert:

    _SerialRegex = re.compile(r"^(?=.*[0-9])[0-9A-Z]{15}$")
    # The encoded object identifier 2.5.4.3
    _CommonNameOid = b"\x55\x04\x03"


    # Returns the serial number of the printer the MQTT client is connected to.
    # Returns None if it's not available, this never throws.
    @staticmethod
    def GetSerialNumber(client:Any) -> Optional[str]:
        try:
            sock = client.socket()
            if not isinstance(sock, ssl.SSLSocket):
                return None
            # The parsed certificate isn't available because we don't verify it, so we need to use the binary form.
            cert = sock.getpeercert(binary_form=True)
            if cert is None:
                return None
            return BambuCert.ParseSerialNumber(cert)
        except Exception:
            return None


    # Returns the subject's common name if it's a serial number.
    @staticmethod
    def ParseSerialNumber(derCert:bytes) -> Optional[str]:
        # Certificate -> TBSCertificate -> [version], serialNumber, signature, issuer, validity, subject, ...
        tbsCert = BambuCert._ReadChildren(BambuCert._ReadChildren(derCert)[0][1])[0][1]
        fields = BambuCert._ReadChildren(tbsCert)
        hasVersion = fields[0][0] == 0xA0
        subject = fields[5 if hasVersion else 4][1]
        for (_, nameSet) in BambuCert._ReadChildren(subject):
            for (_, attribute) in BambuCert._ReadChildren(nameSet):
                oidAndValue = BambuCert._ReadChildren(attribute)
                if oidAndValue[0][1] == BambuCert._CommonNameOid:
                    commonName = oidAndValue[1][1].decode("utf-8")
                    if BambuCert._SerialRegex.match(commonName) is not None:
                        return commonName
        return None


    # Splits DER encoded data into a list of tags and contents.
    @staticmethod
    def _ReadChildren(data:bytes) -> List[Tuple[int, bytes]]:
        result:List[Tuple[int, bytes]] = []
        pos = 0
        while pos < len(data):
            tag = data[pos]
            length = data[pos + 1]
            pos += 2
            if length & 0x80:
                lengthBytes = length & 0x7F
                length = int.from_bytes(data[pos:pos + lengthBytes], "big")
                pos += lengthBytes
            if pos + length > len(data):
                raise ValueError("Unexpected end of certificate")
            result.append((tag, data[pos:pos + length]))
            pos += length
        return result
