"""Reviewed synthetic sample values; independent of mutable saved provider data."""

from datetime import date
from uuid import NAMESPACE_URL, uuid5

KEKOA_CREATION_REQUEST_ID = uuid5(NAMESPACE_URL, "onboard-hq:provider:kekoa-ejemplo")
SAMPLE_START_DATE = date(2026, 12, 1)
INITIAL_STATUSES = {
    "Offer letter": "Signed",
    "Hawaii dental license": "Received",
    "Drug screening": "Scheduled",
    "State NED license": "Outstanding",
    "Insurance credentialing": "Pending",
}
