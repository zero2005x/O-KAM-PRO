package com.okampro.replace.cloud

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The cloud player's decision logic, on the JVM.
 *
 * These cover the three things the screen got wrong: telling a fetch failure
 * from a decode failure, refusing to guess a container the URL does not
 * declare, and never letting a signed URL reach a log.
 */
class CloudPlaybackDiagnosticsTest {

    // --- fetch vs decode -----------------------------------------------------

    @Test
    fun `network and http failures are load failures`() {
        // ERROR_CODE_IO_* from media3-common 1.4.1
        assertEquals(CloudFailureStage.LOAD, CloudPlaybackDiagnostics.stageOf(2000))
        assertEquals(CloudFailureStage.LOAD, CloudPlaybackDiagnostics.stageOf(2001))
        assertEquals(CloudFailureStage.LOAD, CloudPlaybackDiagnostics.stageOf(2004)) // bad HTTP status
        assertEquals(CloudFailureStage.LOAD, CloudPlaybackDiagnostics.stageOf(2005)) // file not found
        assertEquals(CloudFailureStage.LOAD, CloudPlaybackDiagnostics.stageOf(2999))
    }

    @Test
    fun `a playlist that is not a playlist is a load failure`() {
        // The manifest/container parsing family. The media never started, which
        // is the user-visible truth -- it is not "it played but looked wrong".
        assertEquals(CloudFailureStage.LOAD, CloudPlaybackDiagnostics.stageOf(3001))
        assertEquals(CloudFailureStage.LOAD, CloudPlaybackDiagnostics.stageOf(3002)) // manifest malformed
        assertEquals(CloudFailureStage.LOAD, CloudPlaybackDiagnostics.stageOf(3003))
        assertEquals(CloudFailureStage.LOAD, CloudPlaybackDiagnostics.stageOf(3004)) // manifest unsupported
    }

    @Test
    fun `decoder and drm failures are decode failures`() {
        assertEquals(CloudFailureStage.DECODE, CloudPlaybackDiagnostics.stageOf(4001)) // decoder init
        assertEquals(CloudFailureStage.DECODE, CloudPlaybackDiagnostics.stageOf(4003)) // decoding failed
        assertEquals(CloudFailureStage.DECODE, CloudPlaybackDiagnostics.stageOf(4004)) // exceeds capabilities
        assertEquals(CloudFailureStage.DECODE, CloudPlaybackDiagnostics.stageOf(4005)) // format unsupported
        assertEquals(CloudFailureStage.DECODE, CloudPlaybackDiagnostics.stageOf(6000))
    }

    @Test
    fun `a timeout is a load failure and an unknown code is not guessed`() {
        assertEquals(CloudFailureStage.LOAD, CloudPlaybackDiagnostics.stageOf(1003))
        assertEquals(CloudFailureStage.OTHER, CloudPlaybackDiagnostics.stageOf(1000))
        assertEquals(CloudFailureStage.OTHER, CloudPlaybackDiagnostics.stageOf(-102))
    }

    // --- container hint ------------------------------------------------------

    @Test
    fun `a playlist path is recognised`() {
        assertEquals(CloudContainerHint.HLS, CloudPlaybackDiagnostics.containerHintFor("https://h/a/b.m3u8"))
        assertEquals(CloudContainerHint.HLS, CloudPlaybackDiagnostics.containerHintFor("https://h/a/b.m3u"))
        assertEquals(CloudContainerHint.HLS, CloudPlaybackDiagnostics.containerHintFor("https://h/a/b.M3U8"))
    }

    @Test
    fun `a signature in the query does not declare a container`() {
        // The whole point: getURL-style endpoints put the format in the body or
        // a query parameter, and neither is a path extension.
        assertEquals(
            CloudContainerHint.UNKNOWN,
            CloudPlaybackDiagnostics.containerHintFor("https://h/UCS/video/getURL?type=m3u8"),
        )
        assertEquals(
            CloudContainerHint.UNKNOWN,
            CloudPlaybackDiagnostics.containerHintFor("https://h/UCS/video/m3u8File?file=x.m3u8"),
        )
        assertEquals(
            CloudContainerHint.UNKNOWN,
            CloudPlaybackDiagnostics.containerHintFor("https://h/x.mp4?name=a.m3u8"),
        )
    }

    @Test
    fun `an undeclared or extensionless path stays unknown`() {
        assertEquals(CloudContainerHint.UNKNOWN, CloudPlaybackDiagnostics.containerHintFor("https://h/x.mp4"))
        assertEquals(CloudContainerHint.UNKNOWN, CloudPlaybackDiagnostics.containerHintFor("https://h/UCS/video/m3u8File"))
        assertEquals(CloudContainerHint.UNKNOWN, CloudPlaybackDiagnostics.containerHintFor("https://h/a/b."))
        assertEquals(CloudContainerHint.UNKNOWN, CloudPlaybackDiagnostics.containerHintFor(""))
        assertEquals(CloudContainerHint.UNKNOWN, CloudPlaybackDiagnostics.containerHintFor("not a url"))
    }

    // --- redaction -----------------------------------------------------------

    @Test
    fun `the query string never survives redaction`() {
        val signed = "https://region.eye4cloud.com/UCS/video/x.m3u8" +
            "?Expires=1234567890&Signature=SECRETSIGNATURE&token=SECRETTOKEN"
        val redacted = CloudPlaybackDiagnostics.redactUrl(signed)
        assertEquals("https://region.eye4cloud.com/UCS/video/x.m3u8", redacted)
        assertFalse(redacted.contains("SECRET"))
        assertFalse(redacted.contains("Signature"))
        assertFalse(redacted.contains("?"))
    }

    @Test
    fun `credentials in the authority are stripped too`() {
        assertEquals(
            "https://host.example/a/b",
            CloudPlaybackDiagnostics.redactUrl("https://user:pa%40ss@host.example/a/b?x=1"),
        )
    }

    @Test
    fun `fragments are dropped and a queryless url is unchanged`() {
        assertEquals("https://h/a", CloudPlaybackDiagnostics.redactUrl("https://h/a#frag"))
        assertEquals("https://h/a", CloudPlaybackDiagnostics.redactUrl("https://h/a"))
    }

    @Test
    fun `an at sign inside the path is not treated as credentials`() {
        assertEquals(
            "https://h/@scope/pkg",
            CloudPlaybackDiagnostics.redactUrl("https://h/@scope/pkg?sig=1"),
        )
    }

    @Test
    fun `redaction does not throw on a malformed capture`() {
        assertEquals("", CloudPlaybackDiagnostics.redactUrl(""))
        assertEquals("not a url", CloudPlaybackDiagnostics.redactUrl("not a url"))
        assertEquals("http://", CloudPlaybackDiagnostics.redactUrl("http://?a=1"))
    }

    @Test
    fun `hasQuery reports the presence of a signature without reading it`() {
        assertTrue(CloudPlaybackDiagnostics.hasQuery("https://h/a?Signature=x"))
        assertTrue(CloudPlaybackDiagnostics.hasQuery("https://h/a?"))
        assertFalse(CloudPlaybackDiagnostics.hasQuery("https://h/a"))
        assertFalse(CloudPlaybackDiagnostics.hasQuery("https://h/a#frag?notaquery"))
    }
}
