package com.okampro.replace

import android.Manifest
import android.app.DatePickerDialog
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.util.Log
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.GridLayoutManager
import android.app.Dialog
import android.view.View
import com.okampro.replace.databinding.DialogCloudPhotoBinding
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.okampro.replace.auth.AuthRepository
import com.okampro.replace.cloud.CloudEvent
import com.okampro.replace.cloud.CloudEventRepository
import com.okampro.replace.cloud.CloudPhotoStore
import com.okampro.replace.databinding.ActivityCloudEventsBinding
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import java.text.ParsePosition
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

class CloudEventsActivity : AppCompatActivity() {
    private lateinit var binding: ActivityCloudEventsBinding
    private val auth by lazy { AuthRepository(this) }
    private val repo by lazy { CloudEventRepository(this) }
    private val photos = CloudPhotoStore()
    private val dateFormat = SimpleDateFormat("yyyy-MM-dd", Locale.US).apply { isLenient = false }
    private var selectedDate = dateFormat.format(Date())
    private var queryJob: Job? = null
    private var photoDialog: Dialog? = null
    private var permissionAction: (() -> Unit)? = null
    private val storagePermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        val action = permissionAction
        permissionAction = null
        if (granted) action?.invoke() else toast("未取得儲存權限，照片尚未儲存")
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityCloudEventsBinding.inflate(layoutInflater)
        setContentView(binding.root)
        binding.toolbar.setNavigationOnClickListener { finish() }
        selectedDate = savedInstanceState?.getString("date") ?: intent.getStringExtra("date") ?: selectedDate
        binding.etDate.setText(selectedDate)
        binding.btnPickDate.text = selectedDate
        binding.listEvents.layoutManager = GridLayoutManager(this, 2)
        binding.listEvents.adapter = CloudEventAdapter(lifecycleScope, photos, ::openPhoto)
        binding.btnPickDate.setOnClickListener {
            val calendar = Calendar.getInstance().apply { dateFormat.parse(selectedDate)?.let { time = it } }
            DatePickerDialog(this, { _, y, m, d ->
                binding.etDate.setText("%04d-%02d-%02d".format(Locale.US, y, m + 1, d))
                query()
            }, calendar.get(Calendar.YEAR), calendar.get(Calendar.MONTH), calendar.get(Calendar.DAY_OF_MONTH)).apply {
                show()
                getButton(DatePickerDialog.BUTTON_POSITIVE).setTextColor(getColor(R.color.ci_accent))
                getButton(DatePickerDialog.BUTTON_NEGATIVE).setTextColor(getColor(R.color.ci_muted))
            }
        }
        binding.btnQuery.setOnClickListener { query() }
        query()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putString("date", selectedDate)
        super.onSaveInstanceState(outState)
    }

    private fun query() {
        val entered = binding.etDate.text.toString().trim()
        val date = if (entered.matches(Regex("\\d{8}"))) "${entered.take(4)}-${entered.substring(4, 6)}-${entered.takeLast(2)}" else entered
        val position = ParsePosition(0)
        if (!date.matches(Regex("\\d{4}-\\d{2}-\\d{2}")) || dateFormat.parse(date, position) == null || position.index != date.length) {
            binding.etDate.error = "請輸入有效日期，例如 2026-09-05"
            return
        }
        selectedDate = date
        binding.etDate.setText(date)
        binding.btnPickDate.text = date
        val did = AppSession.selectedDevice?.uid
        val username = auth.activeUsername
        val password = auth.activePassword
        if (did.isNullOrBlank()) { binding.tvStatus.text = "請先從裝置列表選擇相機"; return }
        if (username.isNullOrBlank() || password.isNullOrBlank()) { binding.tvStatus.text = "請重新登入後查詢"; return }
        queryJob?.cancel()
        (binding.listEvents.adapter as CloudEventAdapter).submit(emptyList())
        binding.tvStatus.text = "正在查詢 $date…"
        binding.tvSummary.text = "正在讀取事件"
        binding.emptyState.visibility = View.VISIBLE
        binding.tvEmpty.text = "正在尋找這天的照片…"
        queryJob = lifecycleScope.launch {
            try {
                val events = repo.queryEvents(username, password, did, date)
                (binding.listEvents.adapter as CloudEventAdapter).submit(events.sortedByDescending { it.epochSec })
                binding.emptyState.visibility = if (events.isEmpty()) View.VISIBLE else View.GONE
                binding.tvEmpty.text = "這一天沒有事件照片\n試試其他日期"
                binding.tvSummary.text = "${events.size} 個時刻 · 點擊照片查看"
                binding.tvStatus.text = if (events.isEmpty()) "$date 沒有事件，請選擇其他日期" else "$date · ${events.size} 個事件"
                Log.i("CloudEvents", "events=${events.size} date=$date")
            } catch (e: CancellationException) { throw e
            } catch (e: Exception) {
                Log.w("CloudEvents", "query failed: ${e.javaClass.simpleName}")
                binding.tvStatus.text = "查詢失敗 · 請重新整理"
                binding.tvSummary.text = "暫時無法取得照片"
                binding.emptyState.visibility = View.VISIBLE
                binding.tvEmpty.text = "無法載入照片\n請確認網路與登入狀態後重試"
            }
        }
    }

    private fun openPhoto(event: CloudEvent) {
        photoDialog?.dismiss()
        val content = DialogCloudPhotoBinding.inflate(layoutInflater)
        val image = content.photoImage
        val status = content.photoStatus
        val stamp = SimpleDateFormat("MM月dd日 HH:mm:ss", Locale.TAIWAN).format(Date(event.epochSec * 1000))
        val dialog = Dialog(this, R.style.Theme_CloudIris_Photo)
        dialog.setContentView(content.root)
        content.photoToolbar.title = stamp
        content.photoToolbar.setNavigationOnClickListener { dialog.dismiss() }
        photoDialog = dialog
        dialog.show()
        dialog.window?.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        val saveButton = content.savePhoto
        saveButton.isEnabled = false
        var photo: CloudPhotoStore.Photo? = null
        val loadJob = lifecycleScope.launch {
            try {
                photo = photos.load(event.photoUrl)
                image.setImageBitmap(photo!!.bitmap)
                status.text = "${photo!!.bitmap.width}×${photo!!.bitmap.height} · 雲端快照"
                saveButton.isEnabled = true
            } catch (e: CancellationException) { throw e
            } catch (_: Exception) { status.text = "照片載入失敗或已過期，請關閉後重新查詢" }
        }
        val saveAction: () -> Unit = save@{
            val loaded = photo ?: return@save
            if (!dialog.isShowing) return@save
            saveButton.isEnabled = false
            dialog.setCancelable(false)
            content.photoToolbar.setNavigationOnClickListener { }
            status.text = "正在儲存…"
            lifecycleScope.launch {
                try {
                    photos.save(applicationContext, loaded)
                    status.text = "已儲存至相簿 · ${loaded.bitmap.width}×${loaded.bitmap.height}"
                    saveButton.text = "已儲存"
                    toast("照片已儲存至相簿 O-KAM")
                    Log.i("CloudPhotos", "saved JPEG ${loaded.bitmap.width}x${loaded.bitmap.height}")
                } catch (e: CancellationException) { throw e
                } catch (_: Exception) {
                    status.text = "儲存失敗，請檢查可用空間後重試"
                    saveButton.isEnabled = true
                } finally {
                    dialog.setCancelable(true)
                    content.photoToolbar.setNavigationOnClickListener { dialog.dismiss() }
                }
            }
        }
        saveButton.setOnClickListener {
            if (Build.VERSION.SDK_INT <= 28 && checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) != PackageManager.PERMISSION_GRANTED) {
                permissionAction = saveAction
                storagePermission.launch(Manifest.permission.WRITE_EXTERNAL_STORAGE)
            } else saveAction()
        }
        dialog.setOnDismissListener { loadJob.cancel(); permissionAction = null; photoDialog = null }
    }

    private fun toast(message: String) = Toast.makeText(this, message, Toast.LENGTH_SHORT).show()
    override fun onDestroy() {
        photoDialog?.dismiss()
        binding.listEvents.adapter = null
        super.onDestroy()
    }
}
