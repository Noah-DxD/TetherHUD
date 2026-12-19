package com.Obscrum.pchwmonitor

import android.content.Intent
import android.content.pm.ActivityInfo
import android.os.Bundle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.app.AppCompatDelegate
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.core.os.LocaleListCompat
import com.Obscrum.pchwmonitor.ui.instrument.InstrumentWindowEffects
import com.Obscrum.pchwmonitor.ui.navigation.AppNavHost
import com.Obscrum.pchwmonitor.ui.theme.PcHWMonitorTheme

class MainActivity : AppCompatActivity() {
    private val monitorViewModel: MonitorViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
        enableEdgeToEdge()
        configureImmersiveMode()
        handleTelemetryIntent(intent)
        setContent {
            val viewModel = monitorViewModel
            val settings by viewModel.settings.collectAsState()
            val customBackgroundBitmap by viewModel.customBackgroundBitmap.collectAsState()
            val connection by viewModel.activeConnection.collectAsState()
            LaunchedEffect(settings.language) {
                applyLanguage(settings.language)
            }
            InstrumentWindowEffects(
                window = window,
                settings = settings,
                status = viewModel.activeStatus,
                connection = connection,
            )
            PcHWMonitorTheme(
                themeMode = settings.theme,
                paletteId = settings.themePaletteId,
                customBackgroundEnabled = settings.customBackgroundEnabled,
                customBackgroundBitmap = customBackgroundBitmap,
            ) {
                AppNavHost(viewModel = viewModel)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleTelemetryIntent(intent)
        configureImmersiveMode()
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) configureImmersiveMode()
    }

    private fun handleTelemetryIntent(intent: Intent?) {
        if (intent?.getBooleanExtra(EXTRA_USB, false) != true) return
        val host = intent.getStringExtra(EXTRA_HOST) ?: "127.0.0.1"
        if (host !in setOf("127.0.0.1", "localhost", "::1")) return
        val port = intent.getIntExtra(EXTRA_PORT, 8765).takeIf { it in 1..65535 } ?: 8765
        monitorViewModel.applyUsbBootstrap(port, intent.getStringExtra(EXTRA_TOKEN))
        // Do not restore an old USB credential when Android recreates the activity.
        intent.removeExtra(EXTRA_TOKEN)
        intent.removeExtra(EXTRA_USB)
    }

    private fun configureImmersiveMode() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowInsetsControllerCompat(window, window.decorView).apply {
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            hide(WindowInsetsCompat.Type.systemBars())
        }
    }

    companion object {
        private const val EXTRA_USB = "pchw_usb"
        private const val EXTRA_HOST = "pchw_host"
        private const val EXTRA_PORT = "pchw_port"
        private const val EXTRA_TOKEN = "pchw_token"
    }

    private fun applyLanguage(language: String?) {
        val current = AppCompatDelegate.getApplicationLocales().toLanguageTags()
        val target = language ?: ""
        if (target == current) return
        if (target.isEmpty()) {
            AppCompatDelegate.setApplicationLocales(LocaleListCompat.getEmptyLocaleList())
        } else {
            AppCompatDelegate.setApplicationLocales(LocaleListCompat.forLanguageTags(target))
        }
    }
}
