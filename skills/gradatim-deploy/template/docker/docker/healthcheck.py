import sys
import urllib.error
import urllib.request

try:
    urllib.request.urlopen("http://127.0.0.1:8000/login/", timeout=4)
except urllib.error.HTTPError:
    # Any HTTP answer means Django is serving; ALLOWED_HOSTS may reject the loopback name with a 400.
    pass
except OSError as e:
    sys.exit(f"web is not answering: {e}")
