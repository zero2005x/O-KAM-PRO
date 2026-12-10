/*
 * tls.js — A-plane agent for the O-KAM Pro interceptor.
 *
 * The official app is Flutter; its cloud HTTP (Dio -> dart:io -> BoringSSL) is
 * validated and encrypted inside libflutter.so and ignores the Android system
 * proxy / user CA store. Instead of MITM'ing the network we read the app's own
 * plaintext buffers at the BoringSSL boundary:
 *
 *   int SSL_write(SSL* ssl, const void* buf, int num)  -> plaintext request
 *   int SSL_read (SSL* ssl,       void* buf, int num)  -> plaintext response
 *
 * This needs no CA install, no proxy, no iptables, and no pinning bypass (the
 * app completes a normal TLS handshake with the real server; we just observe).
 * We also probe libssl.so / libokhttp-style stacks as a fallback so plugin
 * traffic that does not go through Flutter is still captured.
 *
 * Every read/write chunk is forwarded to the Python driver, which reassembles
 * per-SSL streams, logs request lines, and carves out JPEG bodies (the cloud
 * person/motion photos).
 */

'use strict';

function tell(meta, buf) {
  try { send(meta, buf || null); } catch (e) {}
}

// BoringSSL/OpenSSL is usually statically linked into libflutter.so on Android,
// but keep a candidate list so odd builds still resolve.
var CANDIDATE_LIBS = ['libflutter.so', 'libssl.so', 'libboringssl.so'];

function findSslExport(name) {
  for (var i = 0; i < CANDIDATE_LIBS.length; i++) {
    var m = Process.findModuleByName(CANDIDATE_LIBS[i]);
    if (m === null) { continue; }
    var p = null;
    try { p = m.getExportByName(name); } catch (e) {}
    if (p !== null && p !== undefined) { return { ptr: p, lib: CANDIDATE_LIBS[i] }; }
  }
  // last resort: scan every loaded module for the symbol
  var hit = null;
  Process.enumerateModules().some(function (m) {
    var p = null;
    try { p = m.getExportByName(name); } catch (e) {}
    if (p !== null && p !== undefined) { hit = { ptr: p, lib: m.name }; return true; }
    return false;
  });
  return hit;
}

function hookWrite() {
  var w = findSslExport('SSL_write');
  if (w === null) {
    tell({ agent: 'tls', kind: 'log', level: 'warn', text: 'SSL_write not found' });
    return;
  }
  Interceptor.attach(w.ptr, {
    onEnter: function (args) {
      this.ssl = args[0];
      this.buf = args[1];
      this.num = args[2].toInt32();
    },
    onLeave: function (retval) {
      var n = retval.toInt32();
      if (n <= 0) { n = this.num; }
      if (n > 0 && !this.buf.isNull()) {
        var slab = null;
        try { slab = this.buf.readByteArray(n); } catch (e) {}
        if (slab !== null) {
          tell({ agent: 'tls', kind: 'tls_out', ts: Date.now(),
                 ssl: this.ssl.toString(), len: n }, slab);
        }
      }
    }
  });
  tell({ agent: 'tls', kind: 'log', text: 'hooked SSL_write in ' + w.lib });
}

function hookRead() {
  var r = findSslExport('SSL_read');
  if (r === null) {
    tell({ agent: 'tls', kind: 'log', level: 'warn', text: 'SSL_read not found' });
    return;
  }
  Interceptor.attach(r.ptr, {
    onEnter: function (args) {
      this.ssl = args[0];
      this.buf = args[1];
    },
    onLeave: function (retval) {
      var n = retval.toInt32();
      if (n > 0 && !this.buf.isNull()) {
        var slab = null;
        try { slab = this.buf.readByteArray(n); } catch (e) {}
        if (slab !== null) {
          tell({ agent: 'tls', kind: 'tls_in', ts: Date.now(),
                 ssl: this.ssl.toString(), len: n }, slab);
        }
      }
    }
  });
  tell({ agent: 'tls', kind: 'log', text: 'hooked SSL_read in ' + r.lib });
}

rpc.exports = {};
setImmediate(function () {
  hookWrite();
  hookRead();
  tell({ agent: 'tls', kind: 'log', text: 'tls agent ready' });
});
