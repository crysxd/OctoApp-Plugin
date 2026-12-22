import json
import os
import time
from typing import Dict, Optional

import requests

from octoapp.logging import LoggerLike
from octoapp.sentry import Sentry


# Provides the descriptions for Bambu's HMS and print error codes.
# This uses Bambu's official code table, the same one Bambu Studio uses.
# The wiki's HMS page can't be used, it loads the codes with JavaScript.
class BambuHmsTable:

    # The table rarely changes, so we keep it on disk and only refresh it once it's older than this.
    CacheMaxAgeSec = 30 * 24 * 60 * 60

    c_FetchedAtSecKey = "FetchedAtSec"
    c_DescriptionsKey = "Descriptions"


    def __init__(self, logger:LoggerLike, localStorageDir:str) -> None:
        self.Logger = logger
        self.LocalStorageDir = localStorageDir
        self._modelId:Optional[str] = None
        self._descriptions:Dict[str, str] = {}
        self._fetchedAtSec:float = 0.0


    # Returns the description for the code or None if there is none.
    # The code must be formatted as in Bambu's tables, see BambuHmsEntry.GetBambuErrorCode.
    def GetDescription(self, printerSn:str, code:str) -> Optional[str]:
        # The first three characters of the serial number identify the printer model. Many codes are only listed
        # for the model they apply to, e.g. the H2D door sensors.
        modelId = printerSn[:3].upper()
        if self._modelId != modelId:
            self._modelId = modelId
            self._LoadFromDisk(modelId)

        if not self._IsFresh():
            try:
                self._Refresh(modelId)
            except Exception as e:
                # Keep using the outdated table if there is one. We try again with the next code.
                Sentry.ExceptionNoSend("Failed to refresh HMS table", e)
        return self._descriptions.get(code)


    def _IsFresh(self) -> bool:
        # A negative age means the clock was changed, we can't trust the timestamp then.
        ageSec = time.time() - self._fetchedAtSec
        return len(self._descriptions) > 0 and 0 <= ageSec < self.CacheMaxAgeSec


    def _Refresh(self, modelId:str) -> None:
        # The table without a model is the fallback for models Bambu doesn't list.
        for params in ({"lang": "en", "d": modelId}, {"lang": "en"}):
            r = requests.get("https://e.bambulab.com/query.php", params=params, timeout=10)
            r.raise_for_status()
            data = r.json().get("data") or {}
            descriptions:Dict[str, str] = {}
            for table in ("device_hms", "device_error"):
                for item in (data.get(table) or {}).get("en") or []:
                    text = (item.get("intro") or "").strip()
                    if text:
                        descriptions[item["ecode"].upper()] = text
            if descriptions:
                self._descriptions = descriptions
                self._fetchedAtSec = time.time()
                self.Logger.info(f"Loaded {len(descriptions)} HMS descriptions for {params}")
                self._SaveToDisk(modelId)
                return
            self.Logger.warning(f"No HMS descriptions available for {params}")


    def _GetFilePath(self, modelId:str) -> str:
        return os.path.join(self.LocalStorageDir, f"bambu-hms-table-{modelId}.json")


    def _LoadFromDisk(self, modelId:str) -> None:
        self._descriptions = {}
        self._fetchedAtSec = 0.0
        filePath = self._GetFilePath(modelId)
        if not os.path.exists(filePath):
            return
        try:
            with open(filePath, "r", encoding="utf-8") as f:
                data = json.load(f)
            descriptions = data[self.c_DescriptionsKey]
            fetchedAtSec = float(data[self.c_FetchedAtSecKey])
            if not isinstance(descriptions, dict):
                raise ValueError("Descriptions are not a dict")
            self._descriptions = descriptions
            self._fetchedAtSec = fetchedAtSec
        except Exception as e:
            self.Logger.warning(f"Failed to load HMS table from disk, fetching it again. {e}")


    def _SaveToDisk(self, modelId:str) -> None:
        try:
            with open(self._GetFilePath(modelId), "w", encoding="utf-8") as f:
                json.dump({
                    self.c_FetchedAtSecKey: self._fetchedAtSec,
                    self.c_DescriptionsKey: self._descriptions,
                }, f)
        except Exception as e:
            self.Logger.warning(f"Failed to write HMS table to disk. {e}")
