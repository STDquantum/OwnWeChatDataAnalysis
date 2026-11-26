import sqlite3
import zipfile
from unittest import mock

import pytest

from wechat_decrypt_tool import sns_export_service as service, sns_media
from wechat_decrypt_tool.routers.sns import _parse_timeline_xml


def _media(index, *, key="", token="", live_url=None):
    if live_url is None:
        live_url = f"http://snsvideo.c2c.wechat.com/snsvideodownload?encfilekey={index}&amp;idx=1"
    return (
        f'<media><id>image-{index}</id><type>2</type>'
        '<url key="image-key" token="image-token">https://mmsns.qpic.cn/image/0</url>'
        '<size width="1920" height="1080"/>'
        '<LivePhoto><liveMedia><id>0</id><type>6</type>'
        f'<url token="{token}" key="url-key">{live_url}</url>'
        '<thumb>http://snsvideo.c2c.wechat.com/thumb?idx=1&amp;size=150</thumb>'
        '<size width="288" height="288" totalSize="9884"/>'
        '<videoDuration>2.378</videoDuration><liveStillImageTimeMs>734</liveStillImageTimeMs>'
        f'<enc key="{key}">1</enc></liveMedia></LivePhoto></media>'
    )


def _timeline(*media):
    return (
        '<TimelineObject><username>wxid_friend</username><createTime>1700000000</createTime>'
        '<ContentObject><type>1</type><mediaList>' + ''.join(media)
        + '</mediaList></ContentObject></TimelineObject>'
    )


def test_live_photo_keeps_own_video_credentials_and_metadata():
    post = _parse_timeline_xml(_timeline(_media(1, key="111", token="video-token")), "")
    assert len(post["media"]) == 1
    image = post["media"][0]
    assert image["type"] == 2
    assert image["urlAttrs"]["key"] == "image-key"
    assert image["size"]["width"] == "1920"
    live = image["livePhoto"]
    assert live["type"] == 6
    assert live["key"] == "111"
    assert live["token"] == "video-token"
    assert live["size"] == {"width": "288", "height": "288", "totalSize": "9884"}
    assert live["videoDuration"] == "2.378"
    assert live["liveStillImageTimeMs"] == 734
    assert "&idx=1" in live["url"]
    assert "&size=150" in live["thumb"]


@pytest.mark.parametrize("extra", ["", "<LivePhoto/>", "<LivePhoto><liveMedia/></LivePhoto>"])
def test_ordinary_or_incomplete_live_photo_preserves_still_image(extra):
    post = _parse_timeline_xml(_timeline(
        '<media><type>2</type><url>https://mmsns.qpic.cn/image/0</url>' + extra + '</media>'
    ), "")
    assert len(post["media"]) == 1
    assert "livePhoto" not in post["media"][0]


def test_export_snapshot_and_prefetch_keep_keys_separate(tmp_path):
    conn = sqlite3.connect(tmp_path / "sns.db")
    conn.execute("CREATE TABLE SnsTimeLine (tid INTEGER, user_name TEXT, content TEXT)")
    conn.execute("INSERT INTO SnsTimeLine VALUES (?, ?, ?)", (
        42, "wxid_friend", _timeline(
            _media(1, key="111"), _media(2, key="222", token="live-token"),
            _media(3).replace(' key="url-key"', ''),
        ),
    ))
    conn.commit()
    conn.close()
    users = service._load_sns_export_snapshot(tmp_path, usernames=["wxid_friend"])
    posts = users[0]["posts"]
    assert [m["livePhoto"]["key"] for m in posts[0]["media"]] == ["111", "222", ""]
    assert "videoKey" not in posts[0]["media"][2]
    with mock.patch.object(service, "_resolve_sns_exact_cached_image_path", return_value=None):
        tasks = service._collect_sns_remote_media_tasks(wxid_dir=tmp_path, posts=posts, use_cache=True)
    videos = [task for task in tasks if task.kind == "video"]
    assert [(task.key, task.token) for task in videos] == [("111", ""), ("222", "live-token"), ("", "")]
    for task in videos:
        url = sns_media.fix_sns_cdn_url(task.url, token=task.token, is_video=True)
        assert url.startswith("https://snsvideo.c2c.wechat.com/")
        assert "image-token" not in url


def test_live_photo_video_host_is_allowed_without_opening_other_hosts():
    assert sns_media.is_allowed_sns_media_host("snsvideo.c2c.wechat.com")
    for host in ["wechat.com", "other.c2c.wechat.com", "snsvideo.c2c.wechat.com.evil.test"]:
        assert not sns_media.is_allowed_sns_media_host(host)


def test_html_export_packages_parsed_live_photo(tmp_path):
    account = tmp_path / "wxid_me"
    account.mkdir()
    image = sns_media.SnsRemoteImageResult(
        payload=b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + (1920).to_bytes(4, "big") + (1080).to_bytes(4, "big"),
        media_type="image/png", source="remote-cache",
    )
    video = tmp_path / "live.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42video")
    post = _parse_timeline_xml(_timeline(_media(1, key="111")), "")
    post["id"] = "42"
    job = service.ExportJob(export_id="live-photo", account=account.name, options={
        "scope": "selected", "usernames": ["wxid_friend"], "format": "html",
        "useCache": True, "outputDir": str(tmp_path), "fileName": "live.zip",
    })
    with (
        mock.patch.object(service, "sync_sns_realtime_timeline_latest", return_value={"status": "noop"}),
        mock.patch.object(service, "_load_sns_users", return_value=[{
            "username": "wxid_friend", "displayName": "Friend", "postCount": 1,
        }]),
        mock.patch.object(service, "list_sns_timeline", return_value={"timeline": [post], "hasMore": False}),
        mock.patch.object(service, "_resolve_account_wxid_dir", return_value=account),
        mock.patch.object(service, "_get_cached_sns_remote_image", return_value=image),
        mock.patch.object(service, "_get_cached_sns_remote_video", return_value=video) as cached_video,
    ):
        output = service.SnsExportManager()._run_job(job, account)
    assert cached_video.called
    assert all(call.kwargs["key"] == "111" for call in cached_video.call_args_list)
    with zipfile.ZipFile(output) as archive:
        page_name = next(name for name in archive.namelist() if name.startswith("sns_") and name.endswith(".html"))
        page = archive.read(page_name).decode("utf-8")
        assert "wse-live-photo" in page
        assert "实况" in page
        assert '<video src="media/videos/' in page
        assert any(name.startswith("media/videos/") for name in archive.namelist())
