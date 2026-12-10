/*
 * p2p.js — B-plane agent for the O-KAM Pro interceptor.
 *
 * Target process: com.okampro.oksmart (official app, Flutter + com.vstarcam JNI).
 * Goal: capture, in plaintext, everything the official app does over the P2P
 * (CS2/PPPP) transport implemented by libOKSMARTPPCS.so, so the SD-clip and
 * cloud-photo download command sequence can be replicated in android-project.
 *
 * Strategy (belt-and-suspenders; whichever path the build actually uses wins):
 *   - native  client_write_cgi(void*, const char* cgi, int)   -> outbound CGI
 *   - native  client_read(void*, int ch, void* buf, ...)      -> decrypted inbound (fast path)
 *   - Java    JNIApi.writeCgi / writeCgiNVR                    -> outbound CGI (redundant)
 *   - Java    JNIApi.write                                     -> outbound binary
 *   - Java    *!commandListener implementors                  -> decrypted inbound (JNI path)
 *
 * Every event is forwarded to the Python driver via send({...}, <ArrayBuffer|null>).
 */

'use strict';

var LIB = 'libOKSMARTPPCS.so';

function nowTag() { return Date.now(); }

function tell(meta, buf) {
  try { send(meta, buf || null); } catch (e) { /* driver gone */ }
}

/* Convert a Java byte[] to an ArrayBuffer (used on the commandListener path). */
function jbytesToArrayBuffer(jbytes) {
  var len = jbytes.length;
  var u8 = new Uint8Array(len);
  for (var i = 0; i < len; i++) { u8[i] = jbytes[i] & 0xff; }
  return u8.buffer;
}

/* -------------------------------------------------------------------------- */
/* Native hooks (no Java runtime required).                                   */
/* -------------------------------------------------------------------------- */
function hookNative() {
  var mod = Process.findModuleByName(LIB);
  if (mod === null) {
    tell({ agent: 'p2p', kind: 'log', level: 'warn',
           text: LIB + ' not loaded yet; native hooks skipped' });
    return;
  }

  var pCgi = null;
  try { pCgi = mod.getExportByName('client_write_cgi'); } catch (e) {}
  if (pCgi !== null && pCgi !== undefined) {
    Interceptor.attach(pCgi, {
      onEnter: function (args) {
        var cgi = '';
        try { cgi = args[1].readUtf8String(); } catch (e) {
          try { cgi = args[1].readCString(); } catch (e2) { cgi = '<unreadable>'; }
        }
        tell({ agent: 'p2p', kind: 'cgi', source: 'native.client_write_cgi',
               ts: nowTag(), ptr: args[0].toString(), cgi: cgi });
      }
    });
    tell({ agent: 'p2p', kind: 'log', text: 'hooked native client_write_cgi @ ' + pCgi });
  }

  // int client_read(void* ptr, int channel, void* buf, int size, int timeoutMs, int* received)
  var pRead = null;
  try { pRead = mod.getExportByName('client_read'); } catch (e) {}
  if (pRead !== null && pRead !== undefined) {
    Interceptor.attach(pRead, {
      onEnter: function (args) {
        this.ch = args[1].toInt32();
        this.buf = args[2];
        this.recv = args[5]; // int* received (may be NULL on some builds)
      },
      onLeave: function (retval) {
        var n = -1;
        try { if (!this.recv.isNull()) { n = this.recv.readInt(); } } catch (e) {}
        if (n <= 0) { n = retval.toInt32(); }
        if (n > 0 && !this.buf.isNull()) {
          var slab;
          try { slab = this.buf.readByteArray(n); } catch (e) { slab = null; }
          if (slab !== null) {
            tell({ agent: 'p2p', kind: 'inbound', source: 'native.client_read',
                   ts: nowTag(), channel: this.ch, len: n }, slab);
          }
        }
      }
    });
    tell({ agent: 'p2p', kind: 'log', text: 'hooked native client_read @ ' + pRead });
  } else {
    tell({ agent: 'p2p', kind: 'log', level: 'info',
           text: 'client_read export not found (JNI build likely uses commandListener path)' });
  }
}

/* -------------------------------------------------------------------------- */
/* Java hooks (com.vstarcam.JNIApi + commandListener implementors).           */
/* -------------------------------------------------------------------------- */
function hookJava() {
  Java.perform(function () {
    // -- outbound CGI (redundant with native, but guaranteed on the JNI path) --
    try {
      var JNIApi = Java.use('com.vstarcam.JNIApi');

      ['writeCgi', 'writeCgiNVR'].forEach(function (name) {
        if (JNIApi[name] === undefined) { return; }
        JNIApi[name].overloads.forEach(function (ov) {
          ov.implementation = function () {
            var cgi = arguments.length >= 2 ? ('' + arguments[1]) : '<n/a>';
            tell({ agent: 'p2p', kind: 'cgi', source: 'java.JNIApi.' + name,
                   ts: nowTag(), cgi: cgi });
            return ov.apply(this, arguments);
          };
        });
      });

      // int write(long ptr, int channel, byte[] data, int len) -> outbound binary
      if (JNIApi.write !== undefined) {
        JNIApi.write.overloads.forEach(function (ov) {
          if (ov.argumentTypes.length !== 4) { return; }
          ov.implementation = function (ptr, ch, data, len) {
            try {
              if (data !== null) {
                tell({ agent: 'p2p', kind: 'outbound', source: 'java.JNIApi.write',
                       ts: nowTag(), channel: ch, len: len },
                     jbytesToArrayBuffer(data));
              }
            } catch (e) {}
            return ov.call(this, ptr, ch, data, len);
          };
        });
      }

      // session lifecycle, for correlation
      ['create', 'connect', 'login', 'disconnect', 'destroy'].forEach(function (name) {
        if (JNIApi[name] === undefined) { return; }
        JNIApi[name].overloads.forEach(function (ov) {
          ov.implementation = function () {
            var a = [];
            for (var i = 0; i < arguments.length; i++) {
              var v = arguments[i];
              a.push((typeof v === 'string') ? v : ('' + v));
            }
            tell({ agent: 'p2p', kind: 'lifecycle', ts: nowTag(),
                   method: name, args: a });
            return ov.apply(this, arguments);
          };
        });
      });

      tell({ agent: 'p2p', kind: 'log', text: 'hooked com.vstarcam.JNIApi' });
    } catch (e) {
      tell({ agent: 'p2p', kind: 'log', level: 'warn',
             text: 'JNIApi not found: ' + e });
    }

    // -- inbound decrypted data via the commandListener callback --------------
    // The concrete listener is the plugin class itself, verified on device:
    // com.vstarcam.app_p2p_api.AppP2PApiPlugin implements ClientCommandListener.
    // (Do NOT use the '/s' flag on enumerateMethods — it suppresses all matches
    // on frida 16.7.x and was why this hooked 0 implementors before.)
    var hookedListeners = 0;

    function hookCommandListener(className) {
      try {
        var C = Java.use(className);
        if (C.commandListener === undefined) { return; }
        C.commandListener.overloads.forEach(function (ov) {
          // commandListener(long ptr, byte[] data, int type)
          if (ov.argumentTypes.length !== 3) { return; }
          ov.implementation = function (ptr, data, type) {
            try {
              if (data !== null) {
                tell({ agent: 'p2p', kind: 'inbound', source: 'java.commandListener',
                       klass: className, ts: nowTag(), type: type, len: data.length },
                     jbytesToArrayBuffer(data));
              }
            } catch (e) {}
            return ov.call(this, ptr, data, type);
          };
          hookedListeners++;
        });
      } catch (e) {}
    }

    hookCommandListener('com.vstarcam.app_p2p_api.AppP2PApiPlugin');

    if (hookedListeners === 0) {
      // fallback: discover any other concrete implementor (skip the abstract iface)
      try {
        Java.enumerateMethods('*!commandListener').forEach(function (group) {
          group.classes.forEach(function (klass) {
            if (klass.name.indexOf('ClientCommandListener') >= 0) { return; }
            hookCommandListener(klass.name);
          });
        });
      } catch (e) {
        tell({ agent: 'p2p', kind: 'log', level: 'warn',
               text: 'commandListener enumerate fallback failed: ' + e });
      }
    }
    tell({ agent: 'p2p', kind: 'log',
           text: 'commandListener implementations hooked: ' + hookedListeners });
  });
}

/* -------------------------------------------------------------------------- */
rpc.exports = {};
setImmediate(function () {
  hookNative();
  if (Java.available) {
    hookJava();
  } else {
    tell({ agent: 'p2p', kind: 'log', level: 'warn', text: 'Java runtime unavailable' });
  }
  tell({ agent: 'p2p', kind: 'log', text: 'p2p agent ready' });
});
