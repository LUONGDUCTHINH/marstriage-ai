import io
from unittest.mock import Mock, patch

import pytest
from job_results import get_results
from PIL import Image
from review_backend import ReviewError, validate_mask


def make_image(format_name, mode="L"):
    buffer = io.BytesIO()
    Image.new(mode, (256, 256), 1).save(
        buffer,
        format=format_name,
    )
    return buffer.getvalue()


def test_valid_png_mask():
    validate_mask(make_image("PNG"))


@pytest.mark.parametrize(
    "format_name",
    ["JPEG", "GIF", "BMP", "TIFF", "WEBP"],
)
def test_non_png_rejected_before_decoder(format_name):
    data = make_image(format_name)

    with (
        patch("review_backend.Image.open") as decoder,
        pytest.raises(ReviewError) as exc,
    ):
        validate_mask(data)

    assert exc.value.status == 400
    decoder.assert_not_called()


def test_png_decoder_allowlist():
    data = make_image("PNG")

    with patch(
        "review_backend.Image.open",
        wraps=Image.open,
    ) as decoder:
        validate_mask(data)

    assert decoder.call_args.kwargs["formats"] == ["PNG"]


@pytest.mark.parametrize(
    "version",
    [None, "", "legacy-e0", "unknown-model"],
)
def test_unsupported_model_rejected_before_s3(version):
    job_id = "a" * 32
    token = "b" * 32

    job = {
        "status": "SUCCEEDED",
        "model_version": version,
        "result_bucket": "synthetic-e1",
        "result_key": (f"predictions/{job_id}-{token}/completed.json"),
    }

    s3 = Mock()

    with pytest.raises(ReviewError) as exc:
        get_results(
            job_id,
            "synthetic-owner",
            Mock(return_value=job),
            s3,
            "synthetic-e1",
            Mock(),
            ReviewError,
        )

    assert exc.value.status == 409
    assert not s3.mock_calls
