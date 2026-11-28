import json

from .common import InfoExtractor
from ..utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    traverse_obj,
    url_or_none,
    urljoin,
)


class RaidoriIE(InfoExtractor):
    _VALID_URL = r'https?://(?:www\.)?raidori\.com/fanclub/user/(?P<user_id>\d+)/article/(?P<id>\d+)/?(?:[?#]|$)'
    _TESTS = [{
        'url': 'https://raidori.com/fanclub/user/26708/article/69993',
        'info_dict': {
            'id': '69993',
            'ext': 'mp4',
            'title': '初めてのお耳舐めASMR【1時間じっくり】',
            'uploader': '眠音だらら',
            'uploader_id': '26708',
            'timestamp': 1795789032,
            'tags': ['ライブ配信'],
            'age_limit': 18,
        },
        'params': {
            'skip_download': True,
        },
        'skip': 'Requires authentication (--cookies-from-browser)',
    }, {
        'url': 'https://www.raidori.com/fanclub/user/26708/article/69993/',
        'only_matching': True,
    }]

    _API_URL = 'https://api.raidori.com/query'
    _MEDIA_BASE = 'https://img.raidori.com/'
    _SESSION_COOKIE = '__session_v2'

    # The API only accepts known persisted operation names, but the fields of the
    # query document itself are not restricted, so arbitrary fields may be requested
    _QUERY = '''
        query HooksDomainsArticleUseInsideFanclubArticleLiveStreamingArchivePublicArticle($fanclubArticleID: ID!) {
            publicFanclubArticlesByIDs(ids: [$fanclubArticleID]) {
                id
                title
                body
                plainTextBody
                firstPublishedAt
                thumbnailPath
                isAuthorized
                liveStreamingArchivePath
                liveStreaming { id __typename }
                user { id profile { name twitterScreenName iconURL __typename } __typename }
                insideFanclubArticleTags { id name __typename }
                __typename
            }
        }
    '''

    def _get_bearer_token(self):
        # The __session_v2 cookie value is itself the JWT accepted as bearer token by the API
        for cookie in self.cookiejar:
            domain = cookie.domain.lstrip('.')
            if (cookie.name == self._SESSION_COOKIE
                    and (domain == 'raidori.com' or domain.endswith('.raidori.com'))):
                return cookie.value
        return None

    def _extract_body_videos(self, body, video_id):
        try:
            doc = json.loads(body) if body else None
        except ValueError:
            doc = None

        formats = []

        def walk(node):
            if isinstance(node, dict):
                if node.get('type') == 'video':
                    src = traverse_obj(node, ('attrs', 'src', {url_or_none}))
                    if src:
                        formats.append({
                            'url': urljoin(self._MEDIA_BASE, src),
                            'ext': determine_ext(src, default_ext=None),
                        })
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(doc)
        for index, fmt in enumerate(formats):
            fmt['format_id'] = str(index)
        return formats

    def _real_extract(self, url):
        user_id, video_id = self._match_valid_url(url).group('user_id', 'id')

        token = self._get_bearer_token()
        headers = {
            'Content-Type': 'application/json',
            'Origin': 'https://raidori.com',
            'Referer': 'https://raidori.com/',
        }
        if token:
            headers['Authorization'] = f'Bearer {token}'

        article = traverse_obj(self._download_json(
            self._API_URL, video_id, note='Downloading article info',
            data=json.dumps({
                'operationName': 'HooksDomainsArticleUseInsideFanclubArticleLiveStreamingArchivePublicArticle',
                'query': self._QUERY,
                'variables': {'fanclubArticleID': video_id},
            }).encode(),
            headers=headers,
        ), ('data', 'publicFanclubArticlesByIDs', 0, {dict}))
        if not article:
            raise ExtractorError('Article not found', expected=True)
        if not article.get('isAuthorized'):
            raise ExtractorError(
                'You are not authorized to view this article (a subscription or purchase is required). '
                + self._login_hint(), expected=True)

        formats = []
        archive_path = article.get('liveStreamingArchivePath')
        if archive_path:
            formats = self._extract_m3u8_formats(
                urljoin(self._MEDIA_BASE, archive_path), video_id,
                ext='mp4', m3u8_id='hls', note='Downloading HLS playlist')

        if not formats:
            formats = self._extract_body_videos(article.get('body'), video_id)

        if not formats:
            raise ExtractorError('No video found in this article', expected=True)

        thumbnail = article.get('thumbnailPath')
        return {
            'id': video_id,
            'title': article.get('title') or video_id,
            'description': article.get('plainTextBody') or None,
            'timestamp': int_or_none(article.get('firstPublishedAt')),
            'uploader': traverse_obj(article, ('user', 'profile', 'name')),
            'uploader_id': traverse_obj(article, ('user', 'id')) or user_id,
            'thumbnail': urljoin(self._MEDIA_BASE, thumbnail) if thumbnail else None,
            'tags': traverse_obj(article, ('insideFanclubArticleTags', ..., 'name')),
            'age_limit': 18,
            'formats': formats,
        }
