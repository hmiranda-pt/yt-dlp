import json

from .common import InfoExtractor
from ..utils import (
    OnDemandPagedList,
    filter_dict,
    int_or_none,
    parse_qs,
    traverse_obj,
    unified_timestamp,
    url_or_none,
)


class KemomimirefleBaseIE(InfoExtractor):
    _WEBPAGE_BASE_URL = 'https://kemomimirefle.net'
    _site_settings = None

    def _get_site_settings(self):
        if self._site_settings is None:
            self._site_settings = self._download_json(
                f'{self._WEBPAGE_BASE_URL}/site/settings.json', None,
                note='Fetching site settings', errnote='Unable to fetch site settings') or {}
        return self._site_settings

    def _get_api_base_url(self):
        return traverse_obj(self._get_site_settings(), ('api_base_url', {str})) \
            or 'https://api.kemomimirefle.net/fc'

    def _get_fanclub_site_id(self):
        return traverse_obj(self._get_site_settings(), ('fanclub_site_id', {str}))

    def _call_api(self, path, item_id, **kwargs):
        return self._download_json(
            f'{self._get_api_base_url()}/{path}', video_id=item_id,
            headers={
                'fc_site_id': self._get_fanclub_site_id(),
                'fc_use_device': 'null',
                'Origin': self._WEBPAGE_BASE_URL,
                **kwargs.pop('headers', {}),
            },
            **kwargs)


class KemomimirefleIE(KemomimirefleBaseIE):
    IE_NAME = 'kemomimirefle'
    IE_DESC = 'けもみみれふれ (kemomimirefle.net)'
    _VALID_URL = r'https?://(?:www\.)?kemomimirefle\.net/video/(?P<id>sm[\w-]+)'
    _TESTS = [{
        # public (全編無料) VOD, formerly live
        'url': 'https://kemomimirefle.net/video/smnhuLDgbXYGNsGAaBbmZeBZ',
        'info_dict': {
            'id': 'smnhuLDgbXYGNsGAaBbmZeBZ',
            'ext': 'mp4',
            'title': '【全編無料】絶頂したらだーめ♡ぐっぽり奥までねじこまれる至高の耳舐め♡超高音質な耳舐めASMR♡【かりん】',
            'description': 'md5:e7c730d810bb5e763623d46b4ce7ae12',
            'thumbnail': r're:https?://cdn\.kemomimirefle\.net/public_html/contents/video_pages/\d+/thumbnail_path.*',
            'timestamp': 1793881454,
            'upload_date': '20261105',
            'duration': 3907,
            'view_count': int,
            'comment_count': int,
            'tags': ['全編無料ASMR', 'かりん'],
            'channel': 'けもぷら出張所（Kemoref Plus! Exclusive Website）',
            'live_status': 'was_live',
        },
        'params': {
            'skip_download': True,
        },
    }]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        video_page = traverse_obj(self._call_api(
            f'video_pages/{video_id}', video_id,
            note='Fetching video page info', errnote='Unable to fetch video page info',
        ), ('data', 'video_page', {dict})) or {}

        # video_delivery_target.id 2 = "全ユーザー" (all users); anything else requires a fanclub membership
        if traverse_obj(video_page, ('video_delivery_target', 'id', {int})) != 2:
            self.raise_login_required(
                'This video is only available to fanclub members',
                metadata_available=True, method=None)

        video_type = video_page.get('type')
        live_finished_at = video_page.get('live_finished_at')
        if video_type == 'vod':
            live_status = 'was_live' if live_finished_at else 'not_live'
            payload = {}
        elif video_type == 'live':
            if not video_page.get('live_started_at'):
                live_status = 'is_upcoming'
            elif not live_finished_at:
                live_status = 'is_live'
            else:
                live_status = 'was_live'
            # archived live streams need "dvr" to get the VOD playlist
            payload = {} if live_status != 'was_live' else {'broadcast_type': 'dvr'}
        else:
            live_status = None
            payload = {}

        formats = []
        if live_status == 'is_upcoming':
            self.raise_no_formats(
                f'This live event will begin at {video_page.get("live_scheduled_start_at")}',
                expected=True, video_id=video_id)
        else:
            session_id = traverse_obj(self._call_api(
                f'video_pages/{video_id}/session_ids', f'{video_id}/session',
                data=json.dumps(payload).encode('ascii'),
                headers={'Content-Type': 'application/json'},
                note='Getting session id', errnote='Unable to get session id',
            ), ('data', 'session_id', {str}))

            m3u8_url = traverse_obj(video_page, ('video_stream', 'authenticated_url', {str}))
            if not m3u8_url:
                self.raise_no_formats('No stream URL found', expected=True, video_id=video_id)
            formats = self._extract_m3u8_formats(
                # "authenticated_url" is a format string that contains "{session_id}"
                m3u8_url.format(session_id=session_id),
                video_id, 'mp4', m3u8_id='hls')

        return {
            'id': video_id,
            'formats': formats,
            'live_status': live_status,
            'channel': traverse_obj(self._call_api(
                f'fanclub_sites/{self._get_fanclub_site_id()}/page_base_info', 'site',
                note='Fetching site info', errnote='Unable to fetch site info', fatal=False,
            ), ('data', 'fanclub_site', 'fanclub_site_name', {str})),
            **traverse_obj(video_page, {
                'title': ('title', {str}),
                'description': ('description', {str}),
                'thumbnail': ('thumbnail_url', {url_or_none}),
                'timestamp': ('released_at', {unified_timestamp}),
                'duration': ('active_video_filename', 'length', {int_or_none}),
                'view_count': ('video_aggregate_info', 'total_views', {int_or_none}),
                'comment_count': ('video_aggregate_info', 'number_of_comments', {int_or_none}),
                'tags': ('video_tags', ..., 'tag', {str}),
            }),
        }


class KemomimirefleVideosIE(KemomimirefleBaseIE):
    IE_NAME = 'kemomimirefle:videos'
    IE_DESC = 'けもみみれふれ - 動画一覧 (kemomimirefle.net/videos)'
    _VALID_URL = r'https?://(?:www\.)?kemomimirefle\.net/videos(?:[?#].*)?$'
    _TESTS = [{
        'url': 'https://kemomimirefle.net/videos',
        'info_dict': {
            'id': 'videos',
            'title': 'けもぷら出張所（Kemoref Plus! Exclusive Website）-videos',
        },
        'playlist_mincount': 100,
    }, {
        # query: tag, sort
        'url': 'https://kemomimirefle.net/videos?tag=%E5%85%A8%E7%B7%A8%E7%84%A1%E6%96%99ASMR&sort=-display_date',
        'info_dict': {
            'id': 'videos',
            'title': 'けもぷら出張所（Kemoref Plus! Exclusive Website）-videos',
        },
        'playlist_mincount': 100,
    }]
    _PAGE_SIZE = 12

    def _real_extract(self, url):
        qs = parse_qs(url)
        fanclub_site_id = self._get_fanclub_site_id()
        site_name = traverse_obj(self._call_api(
            f'fanclub_sites/{fanclub_site_id}/page_base_info', 'site',
            note='Fetching site info', errnote='Unable to fetch site info', fatal=False,
        ), ('data', 'fanclub_site', 'fanclub_site_name', {str}))

        def _fetch_page(page):
            response = self._call_api(
                f'v2/fanclub_sites/{fanclub_site_id}/video_pages', 'videos',
                query={
                    **filter_dict({
                        # "tag" in the url becomes "tags[]" in the api
                        'tags[]': traverse_obj(qs, ('tag', 0)),
                        'sort': traverse_obj(qs, ('sort', 0), default='-display_date'),
                        # "vodType" in the url becomes "vod_type" in the api
                        'vod_type': traverse_obj(qs, ('vodType', 0), default='0'),
                    }),
                    'page': page + 1,
                    'per_page': self._PAGE_SIZE,
                },
                note=f'Fetching video list (page {page + 1})',
                errnote=f'Unable to fetch video list (page {page + 1})')
            for content_code in traverse_obj(response, ('data', 'video_pages', 'list', ..., 'content_code')):
                yield self.url_result(
                    f'{self._WEBPAGE_BASE_URL}/video/{content_code}', KemomimirefleIE)

        return self.playlist_result(
            OnDemandPagedList(_fetch_page, self._PAGE_SIZE),
            playlist_id='videos',
            playlist_title=f'{site_name}-videos' if site_name else None)
