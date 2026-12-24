import http.client
import logging
import time
import urllib.error
import urllib.request
from importlib.metadata import version

from ptissunspot.errors import PtissunspotError

TIMEOUT_S = 60
RETRY_DELAYS_S = (1.0, 4.0)

log = logging.getLogger(__name__)


class DownloadError(PtissunspotError):
    pass


def fetch(url: str) -> bytes:
    """GET a URL, retrying when the server or the network fails."""
    request = urllib.request.Request(
        url, headers={"User-Agent": f"ptissunspot/{version('ptissunspot')}"}
    )
    for delay in (*RETRY_DELAYS_S, None):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            error.close()
            failure = f"{url}: HTTP {error.code}"
            if error.code < 500:
                raise DownloadError(failure) from error
        # OSError covers URLError and timeouts; HTTPException covers a
        # connection dropped partway through the body.
        except (OSError, http.client.HTTPException) as error:
            failure = f"{url}: {error}"
        if delay is None:
            raise DownloadError(failure)
        log.warning("%s; retrying in %g s", failure, delay)
        time.sleep(delay)
    raise AssertionError("the last attempt either returns or raises")
