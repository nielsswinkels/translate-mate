import asyncio
import ipaddress
import logging
import socket
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "gclsrc", "dclid", "gbraid", "wbraid",
    "mc_eid", "mc_cid", "msclkid", "twclid", "igshid",
    "_ga", "_gl", "ref", "source",
}

BLOCKED_NETWORKS = [
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]

MAX_CONTENT_SIZE = 5_000_000  # 5 MB
FETCH_TIMEOUT = 15  # seconds


def clean_url(url: str) -> str:
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    cleaned = {k: v for k, v in params.items() if k.lower() not in TRACKING_PARAMS}
    new_query = urlencode(cleaned, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def _validate_url(url: str) -> None:
    """Block SSRF attempts by validating the URL target."""
    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme}")

    hostname = parsed.hostname
    if not hostname:
        raise ValueError("Invalid URL: no hostname")

    # Resolve hostname to IP and check against blocked networks
    try:
        addr_infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        raise ValueError("Could not resolve hostname")

    for family, _, _, _, sockaddr in addr_infos:
        ip = ipaddress.ip_address(sockaddr[0])
        for network in BLOCKED_NETWORKS:
            if ip in network:
                raise ValueError("URL points to a private or reserved IP address")


def _extract_media_from_original(original_html: str) -> list[str]:
    """Extract iframe embeds and video tags from the original page HTML."""
    soup = BeautifulSoup(original_html, "html.parser")
    media_tags = []

    for iframe in soup.find_all("iframe"):
        src = iframe.get("src", "")
        if any(domain in src for domain in [
            "youtube.com", "youtube-nocookie.com", "youtu.be",
            "vimeo.com", "dailymotion.com", "player.",
        ]):
            iframe["loading"] = "lazy"
            if not iframe.get("style"):
                iframe["style"] = "max-width:100%; aspect-ratio:16/9;"
            media_tags.append(str(iframe))

    for video in soup.find_all("video"):
        video["style"] = "max-width:100%;"
        media_tags.append(str(video))

    return media_tags


async def fetch_and_extract(url: str) -> tuple[str | None, str]:
    """Fetch a URL, extract article content.

    Returns (title, html_content) where html_content includes images
    and embedded videos.
    """
    import trafilatura

    cleaned_url = clean_url(url)
    _validate_url(cleaned_url)

    try:
        downloaded = await asyncio.wait_for(
            asyncio.to_thread(trafilatura.fetch_url, cleaned_url),
            timeout=FETCH_TIMEOUT,
        )
    except asyncio.TimeoutError:
        raise ValueError("Fetching the URL timed out. The server may be slow or unresponsive.")
    except Exception as e:
        logger.warning("trafilatura.fetch_url failed for %s: %s", cleaned_url, e)
        downloaded = None

    if downloaded is None:
        raise ValueError("Could not fetch the provided URL. It may be unreachable or behind a paywall.")

    if len(downloaded) > MAX_CONTENT_SIZE:
        raise ValueError("Page content is too large to translate.")

    html_content = await asyncio.to_thread(
        trafilatura.extract,
        downloaded,
        output_format="html",
        include_images=True,
        include_links=True,
        include_comments=False,
    )
    if not html_content:
        raise ValueError("Could not extract article content from this URL.")

    metadata = await asyncio.to_thread(
        trafilatura.bare_extraction, downloaded
    )
    title = metadata.get("title") if metadata else None

    media_tags = _extract_media_from_original(downloaded)
    if media_tags:
        media_html = "\n".join(media_tags)
        html_content += f"\n{media_html}"

    return title, html_content
