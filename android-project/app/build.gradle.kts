import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// ---------------------------------------------------------------------------
// Build-time settings that must not live in the source tree.
//
// secrets.properties is gitignored; secrets.properties.example is the tracked
// template. These are the vendor SDK's *public* wake constants (see the
// template for why they are configurable rather than hardcoded), so the build
// fails loudly with instructions rather than silently shipping a wrong value.
// ---------------------------------------------------------------------------
val secretsFile = rootProject.file("secrets.properties")
val secrets = Properties().apply {
    if (secretsFile.isFile) secretsFile.inputStream().use { load(it) }
}

fun secret(name: String): String =
    (secrets.getProperty(name) ?: System.getenv(name))?.takeIf { it.isNotBlank() }
        ?: throw GradleException(
            "Missing $name.\n" +
                "  Copy android-project/secrets.properties.example to " +
                "android-project/secrets.properties and fill it in.\n" +
                "  These are the vendor SDK's public wake constants; the " +
                "template explains where they come from."
        )

android {
    namespace = "com.okampro.replace"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.okampro.replace"
        minSdk = 24
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0"
        testInstrumentationRunner = "com.okampro.replace.media.DecoderProbe"

        // The official SDK ships arm64-v8a only.
        ndk {
            abiFilters += "arm64-v8a"
        }

        buildConfigField("String", "WAKE_ACCESS_KEY", "\"${secret("OKAM_WAKE_ACCESS_KEY")}\"")
        buildConfigField("String", "WAKE_SECRET_KEY", "\"${secret("OKAM_WAKE_SECRET_KEY")}\"")
    }

    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/CMakeLists.txt")
            version = "3.22.1"
        }
    }

    buildTypes {
        release {
            // R8 was declared but left off, which left proguard-rules.pro dead
            // and meant the shipped APK kept every class name, every string and
            // every unused code path. The one rule that matters is in
            // proguard-rules.pro: com.vstarcam.** is resolved by exact
            // class/method name from native code and must never be renamed.
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildFeatures {
        viewBinding = true
        // Needed for the WAKE_* fields above. Off by default since AGP 8.
        buildConfig = true
    }

    testOptions {
        // The channel-selection and framing logic is plain Kotlin that happens to
        // log through android.util.Log. Returning defaults for the stubbed
        // android.jar keeps that testable on the JVM instead of only on a device;
        // it says nothing about behaviour that needs a real Android runtime, and
        // nothing here depends on a Log call's return value.
        unitTests.isReturnDefaultValues = true
    }
}

dependencies {
    // JVM unit tests for the media-channel policy and the settings defaults.
    // Device-only checks stay in src/androidTest (DecoderProbe).
    testImplementation("junit:junit:4.13.2")

    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("com.google.android.material:material:1.12.0")
    implementation("androidx.constraintlayout:constraintlayout:2.1.4")
    implementation("androidx.recyclerview:recyclerview:1.3.2")
    implementation("androidx.swiperefreshlayout:swiperefreshlayout:1.1.0")

    // Keystore-backed credential storage for "remember me".
    implementation("androidx.security:security-crypto:1.1.0-alpha06")

    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7.3")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")

    // Cloud video playback. The vendor's cloud stores event clips as HLS, so the
    // hls module is required, not just the base player. media3 was removed once
    // (with the RTSP feature) and is re-added here deliberately: this time the
    // URLs come from an API we will have captured traffic for, not from a
    // guessed RTSP path.
    // 1.4.1 is the last media3 line that targets compileSdk 34.
    implementation("androidx.media3:media3-exoplayer:1.4.1")
    implementation("androidx.media3:media3-exoplayer-hls:1.4.1")
    implementation("androidx.media3:media3-ui:1.4.1")

}

// ---------------------------------------------------------------------------
// Proprietary vendor P2P native libraries are intentionally excluded from Git.
// Fail loudly when assembling an APK without them, while keeping JVM unit
// tests runnable out of the box (pass -PallowMissingVendorLibs=true to bypass).
// ---------------------------------------------------------------------------
val verifyVendorNativeLibs by tasks.registering {
    val jniDir = file("src/main/jniLibs/arm64-v8a")
    val requiredLibs = listOf(
        "libOKSMARTPPCS.so",
        "libOKSMARTJIAMI.so",
        "libOKSMARTSHENGYIN.so",
        "libvp_log.so",
    )
    val allowMissing = project.findProperty("allowMissingVendorLibs")?.toString()?.toBoolean() == true

    doLast {
        if (allowMissing) return@doLast
        val missing = requiredLibs.filterNot { File(jniDir, it).isFile }
        if (missing.isNotEmpty()) {
            throw GradleException(
                "Missing proprietary vendor native libraries in app/src/main/jniLibs/arm64-v8a/:\n" +
                    missing.joinToString("\n") { "  - $it" } + "\n\n" +
                    "This repository does not redistribute vendor binaries.\n" +
                    "Extract them from your own com.okampro.oksmart v3.0.35 APK by running:\n" +
                    "  ./extract-vendor-libs.sh /path/to/com.okampro.oksmart-3.0.35.apk\n" +
                    "(Or pass -PallowMissingVendorLibs=true to skip this check.)"
            )
        }
    }
}

tasks.configureEach {
    if (name == "mergeDebugJniLibFolders" || name == "mergeReleaseJniLibFolders") {
        dependsOn(verifyVendorNativeLibs)
    }
}

