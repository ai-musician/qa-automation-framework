// AGP 9 compiles Kotlin itself: no separate Kotlin plugin.
plugins {
    id("com.android.application")
}

// The API the app calls. 10.0.2.2 is how an Android emulator reaches the machine it runs on, where the tests start
// the mock server on port 5050. Another environment: ./gradlew assembleDebug -PapiBaseUrl=https://api.qa.example
val apiBaseUrl = providers.gradleProperty("apiBaseUrl").getOrElse("http://10.0.2.2:5050")

android {
    namespace = "com.example.mockpayments"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.example.mockpayments"
        minSdk = 26
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
        buildConfigField("String", "API_BASE_URL", "\"$apiBaseUrl\"")
    }

    buildFeatures {
        buildConfig = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}
