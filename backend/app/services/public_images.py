import re


def thumbnail(url: str, *, avatar: bool = False) -> str:
    # Only transform Bilibili originals. Preserve signed URLs and other providers.
    match = re.fullmatch(r'(?:https?:)?//(i\d+\.hdslb\.com/bfs/[^?#@\s]+\.(?:jpe?g|png|webp))',
                         url or '', re.IGNORECASE)
    if not match:
        return url
    size = '128w_128h' if avatar else '480w_270h'
    return f'https://{match[1]}@{size}_1c_75q.webp'
