package app.lingue

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.speech.tts.TextToSpeech
import android.text.InputType
import android.view.WindowInsets
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.EditText
import android.widget.FrameLayout
import java.util.Locale

/** Abre a interface servida pelo Lingue e cobre o que o WebView não tem: voz, microfone e escolha de arquivo. */
class MainActivity : Activity() {
    private lateinit var web: WebView
    private var tts: TextToSpeech? = null
    @Volatile private var ttsReady = false
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private var micRequest: PermissionRequest? = null
    private val prefs by lazy { getSharedPreferences("lingue", MODE_PRIVATE) }
    private val server get() = prefs.getString("server", null)

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        tts = TextToSpeech(this) { ttsReady = it == TextToSpeech.SUCCESS }
        web = WebView(this).apply {
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = false
            settings.mediaPlaybackRequiresUserGesture = false
            addJavascriptInterface(Bridge(), "LingueAndroid")
            webViewClient = Client()
            webChromeClient = Chrome()
        }
        val frame = FrameLayout(this).apply { addView(web) }
        // Android 15+ desenha sob as barras do sistema; o recuo inclui o teclado.
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            frame.setOnApplyWindowInsetsListener { v, insets ->
                val i = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
                v.setPadding(i.left, i.top, i.right, i.bottom)
                WindowInsets.CONSUMED
            }
        }
        setContentView(frame)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(0) { goBack() }
        }
        server?.let { web.loadUrl(it) } ?: askServer(null)
    }

    private fun goBack() { if (web.canGoBack()) web.goBack() else finish() }

    // Até o Android 12; do 13 em diante vale o callback registrado em onCreate.
    @SuppressLint("GestureBackNavigation")
    @Deprecated("Usado até o Android 12")
    override fun onBackPressed() = goBack()

    private fun askServer(problem: String?) {
        val input = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            hint = "https://computador.rede.ts.net:9445"
            setText(server.orEmpty())
        }
        AlertDialog.Builder(this)
            .setTitle("Endereço do servidor")
            .setMessage(problem ?: "Informe o endereço HTTPS do Lingue na sua VPN.")
            .setView(input)
            .setCancelable(false)
            .setPositiveButton("Conectar") { _, _ ->
                val uri = Uri.parse(input.text.toString().trim().trimEnd('/'))
                if (uri.scheme == "https" && !uri.host.isNullOrBlank()) {
                    val address = "https://${uri.encodedAuthority}"
                    prefs.edit().putString("server", address).apply()
                    web.loadUrl(address)
                } else askServer("O endereço precisa começar com https://")
            }
            .setNegativeButton("Fechar") { _, _ -> if (web.url == null || problem != null) finish() }
            .show()
    }

    private fun isServer(uri: Uri): Boolean {
        val home = Uri.parse(server ?: return false)
        return uri.scheme == "https" && uri.encodedAuthority == home.encodedAuthority
    }

    private inner class Client : WebViewClient() {
        // Só o servidor configurado roda aqui dentro, pois a página tem acesso à ponte nativa.
        override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
            if (isServer(request.url)) return false
            try { startActivity(Intent(Intent.ACTION_VIEW, request.url)) } catch (_: ActivityNotFoundException) {}
            return true
        }

        override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
            if (request.isForMainFrame) {
                view.loadUrl("about:blank")
                askServer("Não foi possível conectar. Confira se o Tailscale está ligado e se o computador está acessível.")
            }
        }
    }

    private inner class Chrome : WebChromeClient() {
        override fun onPermissionRequest(request: PermissionRequest) = runOnUiThread {
            val audio = PermissionRequest.RESOURCE_AUDIO_CAPTURE
            when {
                !isServer(request.origin) || audio !in request.resources -> request.deny()
                checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED ->
                    request.grant(arrayOf(audio))
                else -> {
                    micRequest = request
                    requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), MIC)
                }
            }
        }

        override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>, params: FileChooserParams): Boolean {
            fileCallback?.onReceiveValue(null)
            fileCallback = callback
            val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
            return try { startActivityForResult(intent, FILE); true } catch (_: ActivityNotFoundException) { fileCallback = null; false }
        }
    }

    override fun onRequestPermissionsResult(code: Int, permissions: Array<String>, results: IntArray) {
        if (code != MIC) return
        if (results.firstOrNull() == PackageManager.PERMISSION_GRANTED) {
            micRequest?.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE))
        } else micRequest?.deny()
        micRequest = null
    }

    @Deprecated("API clássica, suficiente sem dependências do AndroidX")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        if (code != FILE) return
        fileCallback?.onReceiveValue(if (result == RESULT_OK) data?.data?.let { arrayOf(it) } else null)
        fileCallback = null
    }

    override fun onPause() { tts?.stop(); super.onPause() }
    override fun onDestroy() { tts?.shutdown(); web.destroy(); super.onDestroy() }

    inner class Bridge {
        /** Retorna false se não houver voz instalada para o idioma. */
        @JavascriptInterface
        fun speak(text: String, locale: String, rate: Float): Boolean {
            val engine = tts ?: return false
            if (!ttsReady || engine.setLanguage(Locale.forLanguageTag(locale)) < TextToSpeech.LANG_AVAILABLE) return false
            engine.setSpeechRate(rate)
            return engine.speak(text, TextToSpeech.QUEUE_FLUSH, null, "lingue") == TextToSpeech.SUCCESS
        }

        @JavascriptInterface
        fun stop() { tts?.stop() }

        @JavascriptInterface
        fun changeServer() = runOnUiThread { askServer(null) }
    }

    private companion object { const val MIC = 1; const val FILE = 2 }
}
