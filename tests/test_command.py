import os
import tempfile
import unittest

from ffmini.command import (
    ENCODE, FIX, Options, build, default_output, quality_args, to_string,
)


def opts(**kw):
    base = dict(input="in.mp4", output="out.mp4")
    base.update(kw)
    return Options(**base)


class EncodeTests(unittest.TestCase):
    def test_plain_reencode_defaults(self):
        args = build(opts())
        self.assertEqual(args[:4], ["ffmpeg", "-hide_banner", "-i", "in.mp4"])
        self.assertNotIn("-vf", args)
        self.assertIn("libx264", args)
        self.assertEqual(args[args.index("-crf") + 1], "23")
        self.assertEqual(args[args.index("-pix_fmt") + 1], "yuv420p")
        self.assertEqual(args[args.index("-c:a") + 1], "aac")
        self.assertEqual(args[-3:], ["-movflags", "+faststart", "out.mp4"])

    def test_downscale_and_fps(self):
        args = build(opts(height=720, fps=30))
        vf = args[args.index("-vf") + 1]
        self.assertIn("min(720,ih)", vf)
        self.assertTrue(vf.endswith(",fps=30"))

    def test_audio_copy(self):
        args = build(opts(audio_copy=True))
        self.assertEqual(args[args.index("-c:a") + 1], "copy")
        self.assertNotIn("-b:a", args)

    def test_encoder_quality_args(self):
        self.assertIn("-cq", quality_args("h264_nvenc", 20))
        self.assertIn("-global_quality", quality_args("h264_qsv", 20))
        self.assertIn("-qp_i", quality_args("h264_amf", 20))
        self.assertIn("-crf", quality_args("libx264", 20))
        args = build(opts(encoder="h264_nvenc", quality=28))
        self.assertEqual(args[args.index("-c:v") + 1], "h264_nvenc")
        self.assertEqual(args[args.index("-cq") + 1], "28")


class FixTests(unittest.TestCase):
    def test_audio_pts_reset_matches_reference(self):
        args = build(opts(mode=FIX))
        self.assertIn("[0:a:0]asetpts=PTS-STARTPTS[a]", args)
        self.assertEqual(args[args.index("-c:v") + 1], "copy")
        self.assertEqual(args[args.index("-c:a") + 1], "aac")

    def test_input_flags_go_before_input(self):
        args = build(opts(mode=FIX, fix_genpts=True, fix_ignore_err=True))
        i = args.index("-i")
        self.assertLess(args.index("-fflags"), i)
        self.assertLess(args.index("-err_detect"), i)

    def test_nothing_checked_is_remux(self):
        args = build(opts(mode=FIX, fix_audio_pts=False))
        self.assertEqual(args[args.index("-c") + 1], "copy")
        self.assertNotIn("-filter_complex", args)


class OutputNameTests(unittest.TestCase):
    def test_suffix_and_increment(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "影片 a.mkv")
            out = default_output(src, "_enc")
            self.assertEqual(out, os.path.join(d, "影片 a_enc.mp4"))
            open(out, "w").close()
            self.assertEqual(default_output(src, "_enc"),
                             os.path.join(d, "影片 a_enc_2.mp4"))

    def test_empty_input(self):
        self.assertEqual(default_output("", "_enc"), "")


class QuoteTests(unittest.TestCase):
    def test_quotes_spaces_and_filters(self):
        s = to_string(build(opts(input=r"C:\my dir\中文.mp4", height=720,
                                 mode=ENCODE)))
        self.assertIn(r'"C:\my dir\中文.mp4"', s)
        self.assertIn("\"scale='if(", s)
        self.assertIn(" -map 0:v:0 ", s)

    def test_fix_filter_quoted(self):
        s = to_string(build(opts(mode=FIX)))
        self.assertIn('"[0:a:0]asetpts=PTS-STARTPTS[a]"', s)
        self.assertIn('-map "[a]"', s)


if __name__ == "__main__":
    unittest.main()
