from pathlib import Path
from unittest.mock import patch

import pytest

from babelito_studio.core.muxer import (
    mux_subtitle_into_video,
    select_output_extension,
    select_subtitle_codec,
    target_mux_path,
)


def test_subtitle_codec_selection():
    assert select_subtitle_codec(".mp4") == "mov_text"
    assert select_subtitle_codec(".mkv") == "srt"
    assert select_subtitle_codec(".m4v") == "mov_text"


def test_target_mux_path_with_and_without_ffmpeg(tmp_path: Path):
    mkv = tmp_path / "movie.mkv"
    mp4 = tmp_path / "clip.mp4"
    avi = tmp_path / "old.avi"

    with patch("babelito_studio.core.muxer.shutil.which", return_value=None):
        assert select_output_extension(mp4) == ".mkv"
        assert target_mux_path(mp4) == tmp_path / "clip [ES].mkv"
        assert target_mux_path(mkv) == tmp_path / "movie [ES].mkv"
        assert target_mux_path(avi) == tmp_path / "old [ES].mkv"
        assert target_mux_path(mkv, replace_original=True) == mkv

    with patch("babelito_studio.core.muxer.shutil.which", return_value="/usr/bin/ffmpeg"):
        assert select_output_extension(mp4) == ".mp4"
        assert target_mux_path(mp4) == tmp_path / "clip [ES].mp4"
        assert target_mux_path(mp4, replace_original=True) == mp4


def test_mux_raises_on_missing_inputs(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        mux_subtitle_into_video(tmp_path / "nope.mkv", tmp_path / "nope.srt")
