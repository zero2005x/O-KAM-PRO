package com.okampro.replace.media;

import android.app.Activity;
import android.app.Instrumentation;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaCodecList;
import android.os.Bundle;
import android.util.Log;

/** Isolates platform decoder creation from the camera, JNI SDK, and frame parser. */
public class DecoderProbe extends Instrumentation {
    private Bundle arguments;

    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        this.arguments = arguments;
        start();
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        MediaCodec codec = null;
        try {
            String name = arguments.getString("codec", "auto");
            if ("checks".equals(name)) {
                checkFlags(new byte[]{0,0,0,1,0x40,1}, true, MediaCodec.BUFFER_FLAG_CODEC_CONFIG);
                checkFlags(new byte[]{0,0,0,1,0x40,1,0,0,1,0x26,1}, true, MediaCodec.BUFFER_FLAG_KEY_FRAME);
                checkFlags(new byte[]{0,0,1,0x02,1}, true, 0);
                checkFlags(new byte[]{0,0,1,0x67,1}, false, MediaCodec.BUFFER_FLAG_CODEC_CONFIG);
                checkFlags(new byte[]{0,0,1,0x67,1,0,0,0,1,0x65,1}, false, MediaCodec.BUFFER_FLAG_KEY_FRAME);
                checkFlags(new byte[]{0,0,0,1}, true, 0);
                android.graphics.SurfaceTexture texture = new android.graphics.SurfaceTexture(0);
                android.view.Surface surface = new android.view.Surface(texture);
                H264SurfaceDecoder decoder = new H264SurfaceDecoder(surface, message -> kotlin.Unit.INSTANCE);
                decoder.close();
                decoder.close();
                decoder.resetAfterGap();
                decoder.feed(new VideoFrame(0x10, new byte[]{0,0,1,0x26,1}, new byte[0]));
                surface.release();
                texture.release();
                checkLaunchSettingDefault();
                result.putString("stream", "PASS: Annex-B flags, decoder close lifecycle, launch setting default OFF\n");
                finish(Activity.RESULT_OK, result);
                return;
            }
            for (MediaCodecInfo info : new MediaCodecList(MediaCodecList.REGULAR_CODECS).getCodecInfos()) {
                if (info.isEncoder()) continue;
                for (String type : info.getSupportedTypes()) {
                    if ("video/hevc".equals(type)) Log.i("DecoderProbe", "HEVC candidate=" + info.getName());
                }
            }
            Log.i("DecoderProbe", "creating=" + name + " without camera or SDK");
            codec = "auto".equals(name) ? MediaCodec.createDecoderByType("video/hevc")
                    : MediaCodec.createByCodecName(name);
            result.putString("stream", "Created decoder: " + codec.getName() + "\n");
            Log.i("DecoderProbe", "created=" + codec.getName());
            codec.release();
            codec = null;
            finish(Activity.RESULT_OK, result);
        } catch (Exception e) {
            Log.e("DecoderProbe", "probe failed", e);
            if (codec != null) codec.release();
            result.putString("stream", "Decoder probe failed: " + e.getClass().getSimpleName() + "\n");
            finish(Activity.RESULT_CANCELED, result);
        }
    }

    private static void checkFlags(byte[] payload, boolean hevc, int expected) {
        int actual = AnnexBFlags.flags(payload, hevc);
        if (actual != expected) throw new IllegalStateException("NAL flags: expected=" + expected + " actual=" + actual);
    }

    /**
     * The "open the live view on launch" setting must read OFF for a user who has
     * never touched it — a fresh install, and an install upgraded from a build
     * that had no such key. An untouched preferences file is the honest stand-in
     * for both, and this exercises the same accessor the app uses.
     */
    private void checkLaunchSettingDefault() {
        android.content.Context context = getTargetContext();
        String file = "okam_autoopen_probe";
        context.deleteSharedPreferences(file);
        android.content.SharedPreferences fresh =
                context.getSharedPreferences(file, android.content.Context.MODE_PRIVATE);
        if (com.okampro.replace.prefs.AppPreferences.autoOpenLiveView(fresh)) {
            throw new IllegalStateException(
                    "auto-open live view defaulted ON for an untouched preferences file");
        }
        fresh.edit()
                .putBoolean(com.okampro.replace.prefs.AppPreferences.KEY_AUTO_OPEN_LIVE_VIEW, true)
                .commit();
        if (!com.okampro.replace.prefs.AppPreferences.autoOpenLiveView(fresh)) {
            throw new IllegalStateException("auto-open live view did not persist once set");
        }
        context.deleteSharedPreferences(file);
        Log.i("DecoderProbe", "launch setting default=OFF, set-and-read=ON");
    }
}
