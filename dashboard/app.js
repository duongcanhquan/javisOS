// Lấy host động → mở từ máy khác / đổi cổng vẫn chạy (không hardcode localhost)
const WS_ORIGIN = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}`;
const WS_URL = `${WS_ORIGIN}/ws`;
let ws = null;
let isProcessing = false;      // = phiên ĐANG XEM có lượt chạy không (dẫn xuất từ turns[savedSessionId])
let cancelledTurn = false;     // (giữ để tương thích - không còn dùng)
// ĐA HỘI THOẠI SONG SONG: mỗi phiên giữ trạng thái stream RIÊNG, định tuyến theo session_id. Mở
// "hội thoại mới" KHÔNG giết phiên đang chạy - nó chạy nền + tự lưu, vào Lịch sử bấm lại xem tiếp.
const turns = {};              // sid -> { text, bubble, spoke, running }
if (!window.JavisRunning) window.JavisRunning = new Set();   // sid đang generate → sidebar hiện icon đang chạy
function newSid() { try { return crypto.randomUUID().replace(/-/g, ""); } catch (e) { return Date.now().toString(36) + Math.random().toString(36).slice(2, 10); } }
function setSessionRunning(sid, on) {
  if (!sid) return;
  if (on) window.JavisRunning.add(sid); else window.JavisRunning.delete(sid);
  try { if (window.JavisChatSide && window.JavisChatSide.refresh) window.JavisChatSide.refresh(); } catch (e) {}
}

// Lưu & khôi phục phiên gần nhất (hội thoại + số liệu + session Claude)
const SESSION_KEY = "javis.session.v1";          // legacy (1 slot) — migrate → MAP
const SESSION_MAP_KEY = "javis.session.byBrain.v2"; // { [brainPath]: { convo, sessionId, brain, savedAt } }
const VIEW_BY_BRAIN_KEY = "javis.viewByBrain.v1";   // { [brainPath]: sessionId }
let convo = [];            // [{role:"user"|"javis", text, atts}]
let savedSessionId = null; // session_id của Claude để resume sau khi F5
const stopBtn = document.getElementById("stopBtn");
let stopTag = null;        // tag phiên chat server phát qua message hello → Stop chỉ ngắt phiên MÌNH

function updateStopBtn() {
  const active = isProcessing || voice.isSpeaking();
  stopBtn.style.display = active ? "flex" : "none";
  sendBtn.style.display = active ? "none" : "flex";
}

// Đồng bộ nút gửi/dừng + cờ isProcessing theo lượt của phiên ĐANG XEM (savedSessionId).
function syncActiveUI() {
  const t = savedSessionId ? turns[savedSessionId] : null;
  isProcessing = !!(t && t.running);
  sendBtn.disabled = isProcessing;
  // Đang trả lời thì khoá nút gửi lại của mọi tin (CSS .transcript.busy) cho khỏi chồng lượt.
  try { chatArea.classList.toggle("busy", isProcessing); } catch (e) {}
  updateStopBtn();
}

function stopCurrent(opts) {
  if (!(opts && opts.giuMucTieu)) {
    try { if (window.JavisLenh) window.JavisLenh.dungMucTieu(); } catch (e) {}
  }
  voice.stopSpeaking();
  const sid = savedSessionId;
  // Dừng ĐÚNG phiên đang xem (phiên nền khác vẫn chạy). Server huỷ lượt + gửi turn_done về.
  if (sid && ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ action: "stop", session_id: sid }));
  } else if (sid) {
    // WebSocket đang reconnect vẫn Stop được qua HTTP; job không còn phụ thuộc connection cũ.
    fetch("/stop", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sid }),
    }).catch(() => {});
  }
  hideActivity();
  if (sid && turns[sid]) turns[sid].running = false;
  setSessionRunning(sid, false);
  if (!handsFreeActive()) setOrbState("", "SẴN SÀNG");
  syncActiveUI();
}
function handsFreeActive() { return typeof handsFree !== "undefined" && handsFree; }
function currentBrainPath() {
  const v = document.getElementById("graphSource").value;
  return v.startsWith("path:") ? v.slice(5) : "brain";
}

// Elements
const chatArea = document.getElementById("chatArea");
const chatInput = document.getElementById("chatInput");
const sendBtn = document.getElementById("sendBtn");
const voiceBtn = document.getElementById("voiceBtn");
const voiceInterim = document.getElementById("voiceInterim");
const orbState = document.getElementById("orbState");

// Thanh trạng thái đã bỏ tên workspace + ngày tháng (0.9.195) - element có thể không còn,
// nên mọi truy cập phải guard để trang không chết trắng nếu thiếu.
fetch("/config").then(r => r.json()).then(cfg => {
  const name = cfg.workspace_name || "VMOS";
  const wn = document.getElementById("workspaceName");
  if (wn) wn.textContent = name;
  const bt = document.querySelector(".brand-text");
  if (bt) bt.textContent = name;
  if (cfg.workspace_name) document.title = name;
}).catch(() => {});

// ============================================
// Orb state
// ============================================
function setOrbState(state, label) {
  orbState.className = "orb-state " + state;
  orbState.textContent = label;
  const thinking = state === "thinking";
  _thinkingActive = thinking;
  if (javisGraph) javisGraph.setThinking(thinking);
}

// ============================================
// Voice
// ============================================
const voice = new JavisVoice({
  lang: "vi-VN",
  onStart: () => {
    voiceBtn.classList.add("recording");
    setOrbState("listening", handsFree ? "ĐANG NGHE • LUÔN" : "ĐANG NGHE");
    voiceInterim.textContent = "Hãy nói…";
  },
  onInterim: (text) => { voiceInterim.textContent = text; },
  onTranscript: (text) => {
    voiceBtn.classList.remove("recording");
    voiceInterim.textContent = "";
    if (text) {
      if (savedSessionId && turns[savedSessionId] && turns[savedSessionId].running) {
        try { stopCurrent(); } catch (e) {}
      }
      sendMessage(text);
    }
  },
  onEnd: () => {
    voiceBtn.classList.remove("recording");
    // Hands-free: giữ trạng thái chờ nghe lại, đừng reset về SẴN SÀNG cho đỡ nháy
    if (!isProcessing && !handsFree) setOrbState("", "SẴN SÀNG");
  },
  onError: (err) => {
    voiceBtn.classList.remove("recording");
    setOrbState("", "SẴN SÀNG");
    // Mic hỏng hẳn thì TẮT chế độ rảnh tay. Không tắt thì vòng giữ mic 500ms bên dưới cứ mở
    // lại mãi, mỗi lần một hộp thoại chặn - người dùng bấm OK xong nửa giây sau nó nổ tiếp,
    // không còn đường nào bấm vào trang nữa. Đúng cảnh người dùng báo ngày 04/09.
    if (voice.micHong && voice.micHong()) tatRanhTay();
    alertMic(err);
  }
});

// Tai nghe lại: có key Groq thì mic chat gửi âm thanh lên Whisper, chữ trình duyệt chỉ là bản nháp.
// /voice/ear lỗi hoặc tai tắt thì giữ chữ trình duyệt như trước. Không đụng cuộc họp.
async function napTaiNghe() {
  try {
    const ear = await (await fetch("/voice/ear")).json();
    voice.sttUpload = !!(ear && ear.kind === "upload");
    const sel = document.getElementById("qsEar");
    const st = document.getElementById("qsEarStatus");
    if (sel && ear && ear.setting && sel.value !== ear.setting) sel.value = ear.setting;
    if (st) {
      const why = {
        off: "qs.ear_reason_off", chosen: "qs.ear_reason_chosen",
        chosen_unavailable: "qs.ear_reason_chosen_unavailable",
        same_vendor: "qs.ear_reason_same_vendor", best: "qs.ear_reason_best",
        none: "qs.ear_reason_none",
      }[ear && ear.reason] || "qs.ear_reason_none";
      const line = ear && ear.provider
        ? (window.t ? window.t("qs.ear_using", { ear: ear.label || ear.provider }) : ("Đang dùng " + (ear.label || ear.provider)))
        : "";
      const reason = window.t ? window.t(why) : "";
      st.textContent = (line ? line + " " : "") + reason;
    }
  } catch (e) {
    voice.sttUpload = false;
  }
}
napTaiNghe();

// ============================================
// WebSocket
// ============================================
function connect() {
  // Chống nối trùng: connect() giờ được gọi từ HAI đường (chuỗi retry 3s của onclose, và
  // bộ hồi sức sau khi app màn hình chính bị iOS đóng băng nền). Hai đường cùng chạy mà
  // không có chốt này là hai socket song song, mọi tin nhắn về gấp đôi.
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  ws = new WebSocket(WS_URL);
  ws.onclose = () => { setTimeout(connect, 3000); };
  ws.onmessage = (e) => handleMessage(JSON.parse(e.data));
}

// ---- Hồi sức sau giấc ngủ nền (app "Thêm vào màn hình chính" trên iPhone) ----
// iOS đóng băng toàn bộ JS khi app xuống nền: socket chết, tin nhắn đến trong lúc ngủ
// không bao giờ tới luồng live. Tab Safari thường thì user vuốt F5 là xong; app standalone
// KHÔNG có nút reload nào cả - nên phải tự hồi sức: nối lại socket ngay (không đợi chuỗi
// retry 3s bắt kịp) và kéo lại hội thoại đang xem từ server để bù tin đã lỡ.
let _hiddenAt = 0;
document.addEventListener("visibilitychange", () => {
  if (document.hidden) { _hiddenAt = Date.now(); return; }
  _resumeSauNgu(false);
});
// bfcache trả trang về từ bộ nhớ (persisted): trạng thái là ảnh chụp cũ, luôn hồi sức.
window.addEventListener("pageshow", (e) => { if (e.persisted) _resumeSauNgu(true); });
function _resumeSauNgu(force) {
  // Ngủ dưới 20 giây (chuyển app qua lại) thì socket thường còn sống, đừng kéo lại hội
  // thoại một cách ồn ào - trừ khi bfcache (force) vì khi đó không biết đã ngủ bao lâu.
  if (!force && (!_hiddenAt || Date.now() - _hiddenAt < 20000)) return;
  _hiddenAt = 0;
  try { connect(); } catch (e) {}   // đã có chốt chống trùng, gọi thừa vô hại
  // Phiên đang xem có lưu DB thì dựng lại từ server - openStoredSession tự gắn lại bong
  // bóng sống nếu phiên đang generate nền, nên gọi giữa chừng không mất gì.
  if (savedSessionId) { try { openStoredSession(savedSessionId); } catch (e) {} }
}

function handleMessage(data) {
  // Server chào khi kết nối: đồng bộ các job vẫn đang chạy. Job thuộc server,
  // không thuộc WebSocket nên đóng/F5 tab rồi mở lại vẫn xem và Stop được.
  if (data.type === "hello") {
    stopTag = data.stop_tag || null;
    if (window.JavisRunning) window.JavisRunning.clear();
    Object.keys(turns).forEach(sid => { if (turns[sid]) turns[sid].running = false; });
    (data.running || []).forEach(job => {
      const sid = job.session_id;
      if (!sid) return;
      const old = turns[sid] || {};
      turns[sid] = {
        text: (job.text || old.text || ""),
        bubble: old.bubble || null,
        spoke: !!old.spoke,
        running: true,
      };
      setSessionRunning(sid, true);
    });
    syncActiveUI();
    notifySessions();
    // Lượt đang chờ gói thuê bao mở lại hạn mức: dựng lại thẻ "tự chạy lại" cho phiên đang xem.
    try { if (window.JavisResume) window.JavisResume.fromHello(data.resumes || [], savedSessionId); } catch (e) {}
    return;
  }

  // Định tuyến theo session_id: sự kiện của phiên ĐANG XEM thì render trực tiếp; phiên nền thì
  // chỉ tích luỹ vào buffer + đánh dấu "đang chạy" ở Lịch sử (server đã tự lưu vào DB).
  const sid = data.session_id || null;
  const isActive = !!sid && sid === savedSessionId;
  // CHỈ khung của một LƯỢT mới được dựng bộ đệm và đánh dấu phiên "đang chạy". Khung NGOÀI
  // lượt (push của việc nền, inbox...) tuyệt đối không được: `turn_done` đã xoá turns[sid] khi
  // lượt kết thúc, nên dựng lại ở đây là HỒI SINH một lượt đã chết với cờ running=true mà
  // không còn turn_done nào tới để hạ nó xuống. Hậu quả: syncActiveUI khoá nút gửi, sendMessage
  // nuốt lặng mọi tin sau đó, vòng giữ mic không mở lại - khung chat chết cứng ở "đang suy nghĩ"
  // ngay sau khi một việc nền báo xong.
  const KHUNG_LUOT = ["status", "tool_call", "tool_result", "stream", "response", "error", "turn_done"];
  const t = !sid ? null
    : (turns[sid] || (KHUNG_LUOT.includes(data.type)
        ? (turns[sid] = { text: "", bubble: null, spoke: false, running: true })
        : null));

  if (data.type === "push") {
    // Tin do việc chạy NỀN đẩy vào (việc Kanban / loop / nhắc hẹn xong), không thuộc lượt
    // hỏi-đáp nào. KHÔNG đụng turns[sid]: lượt đang chạy (nếu có) vẫn stream bình thường,
    // tin này chỉ chèn thêm một bong bóng. Server đã lưu vào kho phiên nên F5 vẫn còn.
    if (isActive) {
      const el = appendJavisMessage(data.content || "");
      recordTurn("javis", data.content || "", null, null);
      scrollBottom();
      if (voice.ttsEnabled) voice.enqueueSpeak(data.content || "");
      try { if (el) el.scrollIntoView({ block: "nearest" }); } catch (e) {}
    }
    // Đang xem phiên KHÁC thì tin vẫn nằm trong kho phiên (server ghi trước khi bắn), chỉ là
    // không hiện ở khung đang mở. Làm tươi Lịch sử để phiên đó nổi lên - không thì kết quả
    // nằm im trong DB và người dùng không có cách nào biết là đã có.
    notifySessions();
    // Một việc nền vừa báo xong = hàng đợi vừa đổi. Hỏi lại ngay thay vì đợi hết nhịp 6 giây,
    // để dải trạng thái không còn khoe một việc vừa kết thúc.
    try { if (window.JavisBackground) window.JavisBackground.refresh(); } catch (e) {}
    return;
  }
  if (data.type === "inbox") {
    // Việc nền vừa để lại một mẩu thư → chấm đỏ trên chuông nhảy NGAY, không đợi tải lại
    // trang. Nếu thư thuộc đúng hội thoại đang mở thì coi như đã đọc luôn: người dùng đang
    // nhìn thẳng vào nội dung, bắt họ bấm thêm một lần nữa trong hòm là đếm hai lần.
    try {
      if (window.JavisInbox) {
        if (sid && sid === savedSessionId) window.JavisInbox.docPhien(sid);
        else window.JavisInbox.refresh();
      }
    } catch (e) {}
    return;
  }
  if (data.type === "status") {
    if (t) t.running = true;
    setSessionRunning(sid, true);
    if (isActive) {
      setOrbState("thinking", "KÍCH HOẠT SUY NGHĨ NÃO");
      // Chip chỉ giữ 4 câu chờ (chat-wait). Status khác (kể cả "wait") không đè rotator.
      syncActiveUI();
    }
  } else if (data.type === "tool_call") {
    // Tool vẫn ghi dải MCP; KHÔNG đè chip chờ bằng "Dang goi: …" / "Đang đọc file".
    if (data.tool) trackMCP(data.tool);
  } else if (data.type === "tool_result") {
    // Im chip: rotator chờ tiếp tục tới khi có stream/response.
  } else if (data.type === "stream") {
    if (!t) return;
    t.text += (data.content || "");
    if (isActive) {
      if (!t.bubble) {
        stopWaitRotate();
        // Cắt TTS câu chờ ngay cả khi engine gửi stream kèm tts:false (Codex/API):
        // không thì loa cứ đọc filler trong lúc chữ đã hiện, rồi lượt cuối dễ bị nuốt.
        if (t.waitFiller) { try { voice.stopSpeaking({ resumeMic: false }); } catch (e) {} t.waitFiller = false; }
        t.bubble = createStreamingBubble();
        const soan = (window.JavisWait && window.JavisWait.first) || "Em làm ngay đây ạ!";
        showActivity(Icons.msg("pen-line", soan));
      }
      t.bubble.querySelector(".bubble").innerHTML = markdownToHtml(t.text);
      scrollBottom();
      // Đọc theo stream: chữ tới đâu loa đọc tới đó (voice.feedStream gom cụm ngắn).
      if (voice.ttsEnabled && data.tts !== false) {
        if (t.waitFiller) { try { voice.stopSpeaking({ resumeMic: false }); } catch (e) {} t.waitFiller = false; }
        const safeChunk = (data.content || "").replace(/<!--[\s\S]*/, "");
        if (safeChunk) {
          setOrbState("speaking", "ĐANG NÓI");
          voice.feedStream(safeChunk);
          t.spoke = true;   // chỉ đánh dấu khi thật sự đẩy chữ vào loa
        }
      }
    }
  } else if (data.type === "response") {
    // Lượt vấp hạn mức gói thuê bao: câu báo đã hiện ở bong bóng lỗi (kèm thẻ tự chạy lại) và
    // server không có câu trả lời nào, nên không vẽ thêm bong bóng "(không có nội dung)".
    if (t && t.limit && !(data.content || "").trim()) {
      if (isActive) { hideActivity(); setOrbState("", "SẴN SÀNG"); }
      refreshUsage();
      return;
    }
    const { clean: askClean, ask } = window.JavisAsk.extract(data.content || "");
    let finalText = askClean || (t && t.text) || "";
    let goalMarker = null;
    if (window.JavisLenh && finalText.indexOf("JAVIS_GOAL") >= 0) {
      const g = window.JavisLenh.tachMucTieu(finalText);
      finalText = g.clean || finalText;
      goalMarker = g.goal;
    }
    try { if (window.JavisLenh) window.JavisLenh.ghiNhan(sid, goalMarker, !!ask); } catch (e) {}
    const shownText = finalText || "_(không có nội dung trả về - thử lại hoặc đổi model)_";
    if (t) t.text = shownText;
    if (isActive) {
      hideActivity();
      let msgEl = t && t.bubble;
      if (!msgEl) msgEl = appendJavisMessage(shownText);
      else msgEl.querySelector(".bubble").innerHTML = markdownToHtml(shownText);
      if (ask) window.JavisAsk.render(msgEl, ask, true);   // chip chỉ mọc khi lượt xong
      _renderCtxLine(msgEl, data);   // lượt này đi đường nào, tốn bao nhiêu
      if (finalText.trim()) recordTurn("javis", finalText, null, ask);
      if (voice.ttsEnabled && t) {
        // Antigravity/CLI final-only + Codex tts:false: chưa feedStream → phải đọc cả câu ở đây.
        // Cắt filler TRƯỚC flush/speak; đừng stopSpeaking khi stream TTS đang đọc dở (spoke).
        if (t.waitFiller) {
          try { voice.stopSpeaking({ resumeMic: false }); } catch (e) {}
          t.waitFiller = false;
        }
        voice.flushStream();
        if (!t.spoke && finalText.trim()) {
          setOrbState("speaking", "ĐANG NÓI");
          voice.speak(finalText);
          t.spoke = true;
        }
      }
      else if (!voice.ttsEnabled) setOrbState("", "SẴN SÀNG");
      maybeAutoLearn();
    }
    refreshUsage();     // cập nhật panel Mức dùng sau mỗi lượt
  } else if (data.type === "error") {
    try { if (window.JavisLenh) window.JavisLenh.baoLoi(sid); } catch (e) {}
    if (t && data.limit) t.limit = data.limit;
    if (isActive) {
      hideActivity();
      const errEl = appendJavisError(data.content);
      setOrbState("", "SẴN SÀNG");
      if (data.limit) {
        // Hết lượt gói thuê bao: câu báo là tin cuối của lượt (server không trả gì thêm), ghi
        // vào convo để F5 còn thấy, rồi gắn thẻ "tự chạy lại" dưới nó (limit-resume.js).
        recordTurn("javis", data.content || "", null, null);
        try { if (window.JavisResume) window.JavisResume.attach(errEl, sid, data.limit); } catch (e) {}
      }
    }
  } else if (data.type === "resume") {
    // Trạng thái lịch tự chạy lại (hẹn / tắt / đang chạy / huỷ) - thẻ tự vẽ lại.
    try { if (window.JavisResume) window.JavisResume.onFrame(data); } catch (e) {}
  } else if (data.type === "system") {
    if (isActive) appendJavisMessage(data.content);
  } else if (data.type === "turn_done") {
    // Lượt của phiên này kết thúc (xong / lỗi / bị dừng): bỏ cờ chạy, dọn buffer, refresh Lịch sử.
    try { if (window.JavisResume) window.JavisResume.turnDone(sid); } catch (e) {}
    if (t) t.running = false;
    setSessionRunning(sid, false);
    if (isActive) syncActiveUI();
    if (sid) delete turns[sid];
    notifySessions();
    // Lượt vừa xong có thể đã giao việc nền. Đây là ĐÚNG khoảnh khắc người dùng đọc câu trả
    // lời "em đã giao 3 việc" và tự hỏi nó có chạy thật không - dải phải trả lời được ngay.
    try { if (window.JavisBackground) window.JavisBackground.refresh(); } catch (e) {}
    try { if (window.JavisLenh) window.JavisLenh.hetLuot(sid); } catch (e) {}
  }
}

// ============================================
// Messages
// ============================================
// Lượt Enter đang ĐỢI file tải lên xong. Chỉ giữ một lượt: bấm Enter hai lần trong lúc chờ
// không được thành hai tin.
let _choTaiLen = null;
let _lenhPrefix = "";
let _lenhLaGoal = false;
function huyTienToLenh() {
  _lenhPrefix = "";
  _lenhLaGoal = false;
}
function sendMessage(text) {
  const msg = (text || chatInput.value).trim();
  // Lệnh / : session-command chạy tại chỗ; skill-command bung thành lời gọi skill.
  const _slash = (window.JavisSlash && msg) ? window.JavisSlash.route(msg) : { type: "passthrough" };
  if (_slash.type === "session") {
    chatInput.value = ""; chatInput.style.height = "auto";
    if (_slash.cmd === "stop") { try { stopCurrent(); } catch (e) {} }
    else { try { newChat(); } catch (e) {} }   // new | reset -> hội thoại mới trên web
    return;
  }
  if (_slash.type === "system") {
    chatInput.value = ""; chatInput.style.height = "auto";
    if (window.JavisLenh) window.JavisLenh.chay(_slash.cmd, _slash.arg);
    return;
  }
  if (window.JavisLenh && window.JavisLenh.dangCoMucTieu() && !_lenhLaGoal) {
    try { window.JavisLenh.chenNgang(savedSessionId); } catch (e) {}
  }
  if (!ws || ws.readyState !== WebSocket.OPEN) { huyTienToLenh(); return false; }
  // File còn ĐANG TẢI LÊN thì đợi nó xong rồi gửi, KHÔNG gửi thiếu. Trước đây dòng lọc
  // `a.path` bên dưới lặng lẽ bỏ file chưa tải xong: dán ảnh hay một đoạn văn dài rồi gõ câu
  // hỏi và Enter ngay là tin bay đi tay không, bong bóng không có ảnh, VMOS cũng không nhận
  // được file - đúng lỗi chủ repo báo 2026-09-10. Chip trên thanh đính kèm vẫn hiện "đang
  // tải..." nên người dùng thấy vì sao tin chưa đi.
  const dangTai = pendingAttachments.filter(a => a.uploading);
  if (dangTai.length) {
    if (!_choTaiLen) {
      showActivity(escapeHtml(window.t("app.att_wait_send")));
      _choTaiLen = Promise.all(dangTai.map(a => a.xong || Promise.resolve())).then(() => {
        _choTaiLen = null;
        const _t = savedSessionId && turns[savedSessionId];
        if (!(_t && _t.running)) hideActivity();
        sendMessage(text);
      });
    }
    return;
  }
  // File tải lên HỎNG cũng không được lặng lẽ bỏ qua: chip đã ghi lý do, thêm một dòng nói
  // thẳng để người dùng gỡ file lỗi hoặc thử lại, rồi mới gửi.
  if (pendingAttachments.some(a => !a.uploading && !a.path)) {
    attachNote = window.t("app.att_failed_send");
    renderChips();
    huyTienToLenh();
    return false;
  }
  const atts = pendingAttachments.filter(a => a.path);
  if (!msg && atts.length === 0) { huyTienToLenh(); return false; }
  if (!savedSessionId) {
    savedSessionId = newSid();                           // hội thoại mới → mint id để định tuyến
    // Đang mở một project ở cột Lịch sử thì hội thoại mới rơi thẳng vào project đó, khỏi phải
    // gắn tay. Gắn NGAY tại đây vì đây là chỗ duy nhất biết "id này vừa được sinh ra".
    try { if (window.JavisProjects) window.JavisProjects.claim(savedSessionId); } catch (e) {}
    // Model đã chọn khi khung chat còn trống -> ghim luôn cho phiên vừa sinh (model-picker.js).
    try { if (window.JavisModelBar) window.JavisModelBar.claimPending(savedSessionId); } catch (e) {}
  }
  const sid = savedSessionId;
  // Phiên đang trả lời thì không gửi chồng lượt. NHƯNG tin từ MIC (hay gõ trong lúc rảnh tay)
  // là người dùng CHEN NGANG: dừng lượt cũ rồi gửi. Nuốt lặng là kẹt cứng vì không có turn_done
  // để hạ cờ processing.
  if (turns[sid] && turns[sid].running) {
    if (!handsFree && !_lenhLaGoal) { huyTienToLenh(); return false; }
    stopCurrent({ giuMucTieu: !!_lenhLaGoal });
  }
  // Đang BUNG NÃO toàn màn (mobile) mà gửi tin thì thu lại: ở trạng thái đó khung chat bị
  // ẩn hẳn, không thu thì người dùng gõ xong không thấy câu trả lời hiện ở đâu cả. Bấm hộ
  // đúng cái nút để đi chung một đường (đổi aria + canh lại khung đồ thị).
  if (document.body.classList.contains("brain-max")) {
    try { document.getElementById("brainMaxBtn").click(); } catch (e) {}
  }
  voice.stopSpeaking();
  window.JavisAsk.freezeAll();   // trả lời rồi thì chip của lượt trước hết bấm được
  appendUserMessage(msg, atts);
  // Lưu cả `url` (đường /upload/raw của file stage): thiếu nó thì F5 xong ảnh trong tin cũ
  // không còn gì để trỏ tới, và bong bóng chỉ còn trơ cái tên file.
  recordTurn("user", msg, atts.map(a => ({ name: a.name, kind: a.kind, url: a.url || "" })));

  // Soạn message gửi VMOS (kèm đường dẫn file trong Sources)
  const _isSkill = _slash.type === "skill";
  let outMsg = _isSkill ? _slash.message : msg;
  if (atts.length) {
    const folders = atts.filter(a => a.kind === "folder");
    const filesOnly = atts.filter(a => a.kind !== "folder");
    const src = atts[0].sources || "", attDir = atts[0].attachments || "";
    if (_isSkill) {
      const lines = atts.map(a => a.kind === "folder"
        ? `- [folder] ${a.path}`
        : `- ${a.path}`).join("\n");
      outMsg = `[File/thư mục đính kèm (đường dẫn), Sources="${src}", Attachments="${attDir}":\n${lines}]\n\n${_slash.message}`;
    } else {
      let parts = [];
      if (folders.length) {
        for (const f of folders) {
          const tree = (f.files || []).map(x => `  - ${x.rel}  →  ${x.staged}`).join("\n");
          parts.push(
            `[Thư mục đính kèm để ĐỌC / THAO TÁC:\n` +
            `Tên: ${f.name}\nGốc stage: ${f.path}\n` +
            `Cây file (${(f.files || []).length}):\n${tree}\n` +
            `Mặc định: đọc và làm theo lệnh user trên thư mục này (đọc hết, tóm tắt, tìm, so sánh…).\n` +
            `CHỈ khi user yêu cầu rõ (vd "lưu vào source", "ingest", "chưng cất", "ghi vào second brain") ` +
            `thì mới chuyển vào Sources="${src}" / wiki. Không tự mass-ingest nếu user không nói.]`
          );
        }
      }
      if (filesOnly.length) {
        const lines = filesOnly.map(a => `- ${a.path}`).join("\n");
        parts.push(
          `[File đính kèm để ĐỌC (đường dẫn):\n${lines}\n` +
          `Mặc định: chỉ đọc file rồi trả lời, KHÔNG tự lưu đi đâu.\n` +
          `CHỈ khi user yêu cầu rõ (vd "lưu vào source", "ingest", "ghi vào second brain") thì mới: ` +
          `chuyển thành .md (ảnh thì đọc hiểu + mô tả) lưu vào Sources="${src}" (ảnh gốc chuyển vào Attachments="${attDir}"), kèm frontmatter source.]`
        );
      }
      const ctx = parts.join("\n\n");
      outMsg = msg
        ? `${ctx}\n\n${msg}`
        : `${ctx}\n\nHãy đọc toàn bộ nội dung đính kèm và phản hồi / tóm tắt nội dung chính.`;
    }
  }
  // File đang ghim chỉ đi vào ĐÚNG cuộc đã mở file đó. Gửi vào mọi cuộc trên trang
  // là hai hội thoại trộn ngữ cảnh (báo 2026-09-15).
  if (pinnedNote && (!pinnedNote.sessionId || pinnedNote.sessionId === sid)) {
    if (!pinnedNote.sessionId) {
      pinnedNote.sessionId = sid;
      _pinSave();
    }
    outMsg = `[FILE ĐANG MỞ trong trình sửa của VMOS: ${pinnedNote.abs}\n`
      + `Đây là file người dùng ĐANG LÀM VIỆC TRÊN ĐÓ - coi như đầu vào của cuộc trò chuyện này. `
      + `Khi được yêu cầu sửa/viết thêm/dọn lại mà không nói rõ file nào thì ghi thẳng vào chính file này. `
      + `Đã đọc trong lượt trước thì khỏi đọc lại nếu không cần.]\n\n${outMsg}`;
  }

  chatInput.value = ""; chatInput.style.height = "auto";
  clearAttachments();
  turns[sid] = { text: "", bubble: null, spoke: false, running: true, waitFiller: false };
  setSessionRunning(sid, true);
  setOrbState("thinking", "KÍCH HOẠT SUY NGHĨ NÃO");
  // Chip chờ hiện ngay, xoay câu khi lượt lâu. TTS đọc từng câu chờ (nếu bật loa),
  // cắt khi chữ thật bắt đầu stream (waitFiller).
  hideActivity();
  startWaitRotate();
  syncActiveUI();
  // Server đóng dấu model đang chạy cho phiên ngay từ tin đầu -> bar hiện "ghim" tại chỗ.
  try { if (window.JavisModelBar) window.JavisModelBar.noteStamped(sid); } catch (e) {}
  if (_lenhPrefix) {
    outMsg = _lenhPrefix + outMsg;
    _lenhPrefix = "";
  }
  if (_lenhLaGoal && window.JavisLenh) {
    try { window.JavisLenh.daGui(sid, { goal: true }); } catch (e) {}
    _lenhLaGoal = false;
  }
  ws.send(JSON.stringify({ message: outMsg, brain: currentBrainPath(), session_id: sid }));
  return true;
}
// Chip lựa chọn (chat-ask.js) gửi đáp án qua đây: bấm chip = y như người dùng gõ tay nhãn đó.
window.JavisSend = sendMessage;
window.JavisChatApi = {
  note: function (md) { try { appendJavisMessage(md); } catch (e) {} },
  sid: function () { return savedSessionId || ""; },
  brain: function () { try { return currentBrainPath(); } catch (e) { return "brain"; } },
  send: function (text, opts) {
    _lenhPrefix = (opts && opts.prefix) || "";
    _lenhLaGoal = !!(opts && opts.goal);
    return sendMessage(text) !== false;
  },
  lastUserText: function () { try { return lastUserText(); } catch (e) { return ""; } },
  dangChay: function (sid) { return !!(sid && turns[sid] && turns[sid].running); },
};
// Module ngoài (limit-resume.js) gửi một khung điều khiển thô lên server. true = đã gửi.
window.JavisWsSend = function (obj) {
  if (!ws || ws.readyState !== WebSocket.OPEN) return false;
  try { ws.send(JSON.stringify(obj)); return true; } catch (e) { return false; }
};

// ============================================
// Lưu / khôi phục phiên
// ============================================
function normBrainKey(p) {
  return String(p || "").replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
}
function sameBrain(a, b) {
  const na = normBrainKey(a), nb = normBrainKey(b);
  if (!na || !nb) return false;
  if (na === nb) return true;
  if (na.endsWith("/" + nb) || nb.endsWith("/" + na)) return true;
  const la = na.split("/").pop(), lb = nb.split("/").pop();
  if (la && lb && la === lb) return true;
  // Dropdown mặc định value="brain" ↔ cột DB lưu đường dẫn tuyệt đối (.../Brain Default
  // hoặc tên mặc định đã đổi: APC.HN, School of Art...). Trước đây chỉ khớp
  // "/brain default" nên bấm hội thoại cũ của não mặc định ĐỔI TÊN bị bỏ qua im lặng —
  // người dùng tưởng không chat được cuộc nào ngoài cuộc mới nhất.
  if (na === "brain" || nb === "brain") {
    const other = na === "brain" ? nb : na;
    if (other === "brain" || other.endsWith("/brain") || other.endsWith("/brain default")) {
      return true;
    }
    const def = defaultBrainIdentity();
    if (def.path && (other === def.path || other.endsWith("/" + def.path.split("/").pop()))) {
      return true;
    }
    if (def.name && (other === def.name || other.endsWith("/" + def.name))) {
      return true;
    }
  }
  return false;
}

/** Não mặc định trên dropdown (value="brain"): tên folder + path tuyệt đối nếu có. */
function defaultBrainIdentity() {
  const out = { name: "", path: "" };
  try {
    const opt = document.querySelector("#graphSource option[value='brain']");
    if (!opt) return out;
    const name = (opt.dataset.brainName || "").trim();
    const path = (opt.dataset.brainPath || "").trim();
    if (name) out.name = normBrainKey(name);
    if (path) out.path = normBrainKey(path);
    if (!out.name && opt.textContent) {
      // Nhãn dạng "APC.HN · 12" → lấy phần trước dấu ·
      out.name = normBrainKey(opt.textContent.split("·")[0]);
    }
  } catch (e) {}
  return out;
}
function loadSessionMap() {
  let map = {};
  try { map = JSON.parse(localStorage.getItem(SESSION_MAP_KEY) || "{}") || {}; } catch (e) { map = {}; }
  if (typeof map !== "object" || Array.isArray(map)) map = {};
  // Migrate bản cũ (1 slot toàn cục) → map theo brain, chỉ 1 lần.
  try {
    const legacy = JSON.parse(localStorage.getItem(SESSION_KEY) || "null");
    if (legacy && (legacy.sessionId || (legacy.convo && legacy.convo.length))) {
      const bk = legacy.brain || "brain";
      if (!map[bk]) map[bk] = legacy;
      localStorage.removeItem(SESSION_KEY);
      localStorage.setItem(SESSION_MAP_KEY, JSON.stringify(map));
    }
  } catch (e) {}
  return map;
}
function saveSessionMap(map) {
  try { localStorage.setItem(SESSION_MAP_KEY, JSON.stringify(map || {})); } catch (e) {}
}
function loadViewByBrain() {
  try {
    const o = JSON.parse(localStorage.getItem(VIEW_BY_BRAIN_KEY) || "{}") || {};
    return (typeof o === "object" && !Array.isArray(o)) ? o : {};
  } catch (e) { return {}; }
}
function saveViewByBrain(o) {
  try { localStorage.setItem(VIEW_BY_BRAIN_KEY, JSON.stringify(o || {})); } catch (e) {}
}
// Đăng nhập mới → khung chat trống (tránh nối mạch/ngữ cảnh cũ). F5 trong phiên đã đăng
// nhập vẫn restore như cũ. Cờ sessionStorage sống qua location.reload() sau /auth/login.
const FRESH_LOGIN_KEY = "javis.freshLogin";
function markFreshLogin() {
  try { sessionStorage.setItem(FRESH_LOGIN_KEY, "1"); } catch (e) {}
}
function consumeFreshLogin() {
  try {
    if (sessionStorage.getItem(FRESH_LOGIN_KEY) === "1") {
      sessionStorage.removeItem(FRESH_LOGIN_KEY);
      return true;
    }
  } catch (e) {}
  return false;
}
function bootChatView() {
  if (consumeFreshLogin()) {
    // Xoá snapshot local của phiên đang xem; danh sách Lịch sử vẫn lấy từ server.
    try { saveSessionMap({}); } catch (e) {}
    try { saveViewByBrain({}); } catch (e) {}
    resetChatView({ skipPersist: true });
    return;
  }
  restoreSession();
}
function persistSession() {
  try {
    const b = (typeof currentBrainPath === "function" ? currentBrainPath() : "") || "brain";
    const map = loadSessionMap();
    map[b] = {
      convo: convo.slice(-200),
      sessionId: savedSessionId,
      brain: b,
      savedAt: Date.now(),
    };
    saveSessionMap(map);
  } catch (e) {}
}
function recordTurn(role, text, atts, ask) {
  convo.push({ role, text: text || "", atts: atts || [], ask: ask || null, ts: Date.now() });
  if (convo.length > 200) convo = convo.slice(-200);
  persistSession();
}
function restoreSession() {
  const want = (typeof currentBrainPath === "function" ? currentBrainPath() : "") || "brain";
  const map = loadSessionMap();
  let s = map[want] || null;
  if (!s) {
    for (const k of Object.keys(map)) {
      if (sameBrain(k, want) || (map[k] && sameBrain(map[k].brain, want))) { s = map[k]; break; }
    }
  }
  if (!s) return;
  // Không bao giờ khôi phục chat của brain khác lên khung đang mở.
  if (s.brain && !sameBrain(s.brain, want)) return;
  convo = Array.isArray(s.convo) ? s.convo : [];
  savedSessionId = s.sessionId || null;
  chatArea.innerHTML = "";
  convo.forEach((t, i) => {
    if (t.role === "user") { appendUserMessage(t.text, t.atts || [], t.ts || 0); return; }
    const el = appendJavisMessage(t.text, t.ts || 0, t.brain || s.brain);
    if (t.ask) window.JavisAsk.render(el, t.ask, i === convo.length - 1);
  });
  if (convo.length) scrollBottom(true);
  try { if (window.JavisResume && savedSessionId) window.JavisResume.renderFor(savedSessionId); } catch (e) {}
  notifySessions();   // panel Lịch sử tô đúng phiên đang xem thay vì không tô cái nào
  syncActiveUI();
}

// ============================================
// Phiên hội thoại lưu DB (panel Lịch sử - sessions-ui.js gọi qua window.JavisSessions)
// ============================================
async function openStoredSession(id) {
  try {
    const sess = await (await fetch(`/sessions/${encodeURIComponent(id)}`)).json();
    if (!sess || sess.error) return;
    const cur = (typeof currentBrainPath === "function" ? currentBrainPath() : "") || "brain";
    // Chặn mở hội thoại của brain khác (tránh trộn khung + ghi tiếp nhầm).
    if (sess.brain && !sameBrain(sess.brain, cur)) {
      console.warn("[javis] bỏ qua session khác brain", sess.brain, "≠", cur);
      try {
        alert(
          "Không mở được hội thoại này: não của cuộc trò chuyện không khớp não đang chọn.\n\n" +
            "Cuộc: " +
            (sess.brain || "?") +
            "\nĐang chọn: " +
            cur
        );
      } catch (e) {}
      return false;
    }
    convo = [];
    hideActivity();
    chatArea.innerHTML = "";
    (sess.messages || []).forEach(m => {
      const ts = m.ts ? Math.round(m.ts * 1000) : 0;   // server lưu epoch giây (sessions.py)
      // convo là thứ được ghi xuống localStorage rồi dựng lại ở lần F5 sau. Nhét bản CÒN khối
      // vào đây là lỗi sống dai qua mọi lần tải lại, dù bong bóng lượt này đã sạch.
      if (m.role === "user") {
        // Server chỉ lưu CHỮ đã gửi (kèm khối ngữ cảnh), không lưu riêng danh sách đính kèm.
        // Đọc lại từ chính khối đó, không thì mở lại hội thoại là ảnh và file biến mất khỏi
        // bong bóng, người dùng không xem lại được mình đã gửi gì (chủ repo báo 2026-09-10).
        const _sach = chuNguoiGo(m.content || "");
        const _atts = docDinhKem(m.content || "");
        appendUserMessage(_sach, _atts, ts);
        convo.push({ role: "user", text: _sach, atts: _atts, ts });
      }
      // sess.brain: server LƯU SẴN brain của phiên (cột brain trong bảng sessions). Trước đây
      // vứt đi nên ảnh trong hội thoại cũ luôn ghép với brain đang chọn - mở hội thoại của
      // brain khác là ảnh hỏng hết. Giữ luôn vào convo để lần khôi phục sau còn dùng.
      else if (m.role === "assistant") { appendJavisMessage(m.content || "", ts, sess.brain); convo.push({ role: "javis", text: m.content || "", atts: [], ts, brain: sess.brain }); }
    });
    savedSessionId = id;          // lượt gửi tiếp theo → server resume đúng phiên này
    try {
      _viewByBrain[cur] = id;
      saveViewByBrain(_viewByBrain);
    } catch (e) {}
    try { if (window.JavisInbox) window.JavisInbox.docPhien(id); } catch (e) {}
    // Phiên này đang generate NỀN → gắn bong bóng SỐNG (kèm phần đã stream) để xem tiếp trực tiếp.
    const t = turns[id];
    if (t && t.running) {
      t.bubble = createStreamingBubble();
      if (t.text) t.bubble.querySelector(".bubble").innerHTML = markdownToHtml(t.text);
      showActivity(Icons.msg("pen-line", (window.JavisWait && window.JavisWait.first) || "Em làm ngay đây ạ!"));
      setOrbState("thinking", "KÍCH HOẠT SUY NGHĨ NÃO");
    }
    // Phiên này đang chờ gói thuê bao mở lại hạn mức → gắn thẻ "tự chạy lại" dưới tin cuối.
    try { if (window.JavisResume) window.JavisResume.renderFor(id); } catch (e) {}
    persistSession();
    scrollBottom(true);
    notifySessions();
    syncActiveUI();
    try { renderChips(); } catch (e) {}
    // Dải việc nền đánh dấu "việc CỦA hội thoại này" theo chat_id, nên đổi phiên là nó sai
    // ngay. Xoá rồi hỏi lại thay vì để chip của phiên trước nằm lại vài giây.
    try { if (window.JavisBackground) window.JavisBackground.reset(); } catch (e) {}
    return true;
  } catch (e) { return false; }
}
// Xoá trắng khung chat về trạng thái "hội thoại mới" - dùng chung cho nút + Hội thoại mới
// và lúc ĐỔI BRAIN (không focus input để đổi brain không bật bàn phím trên mobile).
function resetChatView(opts) {
  convo = [];
  hideActivity();          // dọn chip + timer trước khi xoá trắng khung
  chatArea.innerHTML = "";
  savedSessionId = null;
  // Đổi brain: KHÔNG persist rỗng vào slot brain mới (trước đây ghi đè / xoá snapshot).
  if (!(opts && opts.skipPersist)) persistSession();
  notifySessions();
  syncActiveUI();
  try { renderChips(); } catch (e) {}
  try { if (window.JavisBackground) window.JavisBackground.reset(); } catch (e) {}
}
function newChat() {
  // KHÔNG reset server, KHÔNG đụng lượt đang chạy của phiên khác - chúng chạy nền + tự lưu; vào
  // Lịch sử bấm lại để xem tiếp. Ở đây chỉ mở một khung trống cho hội thoại mới (mint id khi gửi).
  resetChatView();
  try { chatInput.focus(); } catch (e) {}
}
window.JavisSessions = { open: openStoredSession, new: newChat, brain: () => currentBrainPath(), current: () => savedSessionId };
// Báo các UI khác (sidebar Lịch sử trong chat workspace) biết phiên/danh sách vừa đổi
function notifySessions() { try { window.dispatchEvent(new Event("javis:sessions-changed")); } catch (e) {} }

// Hàng nút dưới bong bóng (giờ + gửi lại / sửa lại / copy). Tách sang chat-acts.js để
// test được bằng node; ở đây chỉ là lối thoát khi file đó chưa kịp nạp.
function actsHtml(role, ts, canResend) {
  return window.JavisActs ? window.JavisActs.actsHtml(role, ts, canResend) : "";
}
// Tin chỉ có ảnh (không kèm lời nhắn) thì chẳng có chữ nào để gửi lại. Ở tin của VMOS
// thì cái quyết định là CÂU HỎI ngay trên nó, nên soi tin người dùng cuối cùng đã nằm
// trong khung (chatAppend chèn theo đúng thứ tự nên lúc này nó đã có mặt).
function lastUserText() {
  const els = chatArea.querySelectorAll(".msg-user");
  const el = els.length ? els[els.length - 1] : null;
  return el ? (el.dataset.text || "") : "";
}
// ts === undefined nghĩa là tin VỪA xảy ra; còn khôi phục tin cũ thì truyền ts thật
// (hoặc 0 nếu tin lưu từ trước bản này chưa có mốc giờ, khi đó phần giờ được ẩn).
// Khối ngữ cảnh do CHÍNH dashboard chèn vào ĐẦU tin trước khi gửi: file đang ghim trong trình
// sửa, đường dẫn file đính kèm. Chúng là chỉ dẫn cho model, không phải câu người dùng gõ.
const _KHOI_NGU_CANH = ["[FILE ĐANG MỞ trong trình sửa của VMOS:", "[File đính kèm"];

// Gỡ mấy khối đó ra để lấy lại ĐÚNG câu người dùng đã gõ.
//
// Vì sao cần: lúc gõ, `appendUserMessage` nhận chữ sạch nên bong bóng đúng. Nhưng mở lại hội
// thoại cũ (F5, bấm vào một cuộc trong danh sách) thì `loadSession` dựng bong bóng từ chữ
// SERVER LƯU - tức là bản đã kèm khối. Và khối "file đang ghim" được gửi lại MỖI LƯỢT, nên
// hội thoại càng dài thì càng nhiều bong bóng chỉ toàn chữ máy, còn thanh mốc hội thoại thành
// một dãy dòng giống hệt nhau "[FILE ĐANG MỞ trong trình sửa..." - không nhìn ra câu nào với
// câu nào. Đó đúng là cảnh chủ repo chụp lại (2026-08-12).
//
// Cắt ở ĐÂY chứ không ở từng nơi gọi: hàm này là cửa duy nhất dựng bong bóng người dùng, nên
// mọi đường (gõ mới, F5, mở hội thoại cũ) đi qua cùng một chỗ. Và vì `dataset.text` cũng sạch
// theo, ba thứ đọc ké nó được sửa luôn: thanh mốc hội thoại, nút gửi lại, nút sửa câu hỏi -
// trước đây "gửi lại" một câu cũ là gửi kèm nguyên khối rồi bị chèn thêm khối mới lần nữa.
function chuNguoiGo(text) {
  let s = String(text == null ? "" : text);
  for (let vong = 0; vong < 4; vong++) {   // ghim + đính kèm có thể lồng nhau
    const t = s.replace(/^\s+/, "");
    if (!_KHOI_NGU_CANH.some(k => t.startsWith(k))) break;
    const i = t.indexOf("]\n\n");
    if (i < 0) break;   // không thấy chỗ kết thúc → thà giữ nguyên còn hơn cắt mất câu hỏi
    s = t.slice(i + 3);
  }
  return s;
}
// Chiều ngược của chuNguoiGo: đọc lại DANH SÁCH FILE ĐÍNH KÈM từ khối "[File đính kèm ...]"
// mà sendMessage đã chèn vào đầu tin. Server chỉ lưu chữ đã gửi, không lưu riêng đính kèm,
// nên đây là nguồn duy nhất để mở lại hội thoại mà bong bóng vẫn còn ảnh và thẻ file.
//
// Mỗi dòng "- <đường dẫn stage>" là một file. Tên file = đoạn cuối đường dẫn (nhận cả "/" lẫn
// "\" vì máy chủ có thể là Windows). Ảnh trỏ về /upload/raw?name=<tên> - đúng URL mà /upload
// đã trả lúc tải lên, nên xem lại được y như tin vừa gửi; stage bị dọn thì rơi vào khung
// "không còn xem lại được" như mọi ảnh cũ khác.
const _ANH_EXT = /\.(png|jpe?g|gif|webp|bmp)$/i;
function docDinhKem(text) {
  const out = [];
  let s = String(text == null ? "" : text);
  for (let vong = 0; vong < 4; vong++) {
    const t = s.replace(/^\s+/, "");
    if (!_KHOI_NGU_CANH.some(k => t.startsWith(k))) break;
    const i = t.indexOf("]\n\n");
    if (i < 0) break;
    const khoi = t.slice(0, i);
    if (khoi.startsWith("[File đính kèm")) {
      khoi.split("\n").forEach(dong => {
        const m = /^- (.+)$/.exec(dong.trim());
        if (!m) return;
        const ten = m[1].trim().split(/[\\/]/).pop();
        if (!ten) return;
        out.push({ name: ten, kind: _ANH_EXT.test(ten) ? "image" : "file",
                   url: "/upload/raw?name=" + encodeURIComponent(ten) });
      });
    }
    s = t.slice(i + 3);
  }
  return out;
}
window.JavisChuNguoiGo = chuNguoiGo;   // console.js dùng lại khi dựng bản xem trước hội thoại

// Ảnh/file đính kèm hiện NGAY TRONG bong bóng tin của người dùng.
//
// Trước đây ô này trỏ vào `URL.createObjectURL(file)` - một URL chỉ sống trong tab đang mở,
// và `clearAttachments()` thu hồi nó ngay sau khi gửi. Nên ảnh vừa gửi đã hỏng, F5 một cái
// là mất hẳn (lịch sử chỉ lưu tên + loại), và cũng không bấm phóng to được. Nay ảnh trỏ vào
// `/upload/raw` - chính file trong thư mục stage tạm trên máy chủ - nên xem lại được sau khi
// tải lại trang, và bọc trong `a.jv-img-link` để dùng chung lightbox với mọi ảnh khác.
//
// Staging là chỗ trung chuyển, bị dọn sau vài ngày. Ảnh 404 KHÔNG được để trơ thành ô vỡ:
// `vaAnhHong` đổi nó thành một khung nói thẳng là không xem lại được nữa.
function attachHtml(attachments) {
  if (!attachments || !attachments.length) return "";
  return `<div class="msg-attach">` + attachments.map(a => {
    const url = a.url || a.preview || "";
    if (a.kind === "image" && url) {
      const _u = escapeHtml(url), _t = escapeHtml(a.name || "");
      return `<a class="jv-img-link att-img" href="${_u}" data-img-ten="${_t}"`
        + ` target="_blank" rel="noopener" data-i18n-title="chat.att_zoom"`
        + ` title="${escapeHtml(t("chat.att_zoom"))}">`
        + `<img src="${_u}" alt="${_t}" loading="lazy"></a>`;
    }
    // Ảnh KHÔNG còn URL nào (tin cũ lưu từ bản trước, chỉ có tên + loại): nói thẳng là hết
    // xem lại được, chứ đừng giả vờ nó là một file đính kèm bình thường.
    if (a.kind === "image") return anhHetHan(a.name);
    return `<span class="file-tag">${ic("file-text")} ${escapeHtml(a.name || "")}</span>`;
  }).join("") + `</div>`;
}
// `data-i18n*` đi KÈM chữ đã dịch sẵn, không thay nó: từ điển nạp bằng fetch nên tin dựng lại
// lúc F5 có thể vẽ TRƯỚC khi từ điển về, và khi đó `t()` trả về chính cái khoá. Có thuộc tính
// này thì lượt quét `applyDom()` lúc từ điển về sẽ chữa lại - đúng lưới đã dựng ở 0.52.2.
function anhHetHan(ten) {
  return `<span class="att-mat" data-i18n-title="chat.att_gone_hint"`
    + ` title="${escapeHtml(t("chat.att_gone_hint"))}">`
    + `${ic("image")}<span class="att-mat-ten">${escapeHtml(ten || "")}</span>`
    + `<span class="att-mat-note" data-i18n="chat.att_gone">`
    + `${escapeHtml(t("chat.att_gone"))}</span></span>`;
}
// File tạm đã bị dọn -> ảnh 404. Thay thẻ <img> bằng khung "không còn xem lại được" thay vì
// để trình duyệt vẽ ô ảnh vỡ (người dùng đọc ô vỡ thành "app hỏng", không thành "hết hạn").
function vaAnhHong(root) {
  if (!root) return;
  root.querySelectorAll(".msg-attach img").forEach(img => {
    img.addEventListener("error", () => {
      const link = img.closest("a.att-img") || img;
      const ten = img.getAttribute("alt") || "";
      const tam = document.createElement("span");
      tam.innerHTML = anhHetHan(ten);
      if (link.parentNode) link.replaceWith(tam.firstElementChild || tam);
    }, { once: true });
  });
}

function appendUserMessage(text, attachments, ts) {
  text = chuNguoiGo(text);
  const div = document.createElement("div");
  div.className = "msg msg-user";
  div.dataset.text = text || "";   // giữ nguyên văn để gửi lại / sửa lại đúng chữ gốc
  const attHtml = attachHtml(attachments);
  // Tin dài (>10 dòng hoặc >900 ký tự) thu gọn lại, bấm "Xem thêm" để mở
  const isLong = text && (text.split("\n").length > 10 || text.length > 900);
  const textHtml = text
    ? `<div class="utext${isLong ? " clamped" : ""}">${escapeHtml(text)}</div>` +
      (isLong ? `<button class="clamp-more" type="button">Xem thêm</button>` : "")
    : "";
  div.innerHTML = `<div class="bubble">${textHtml}${attHtml}</div>` +
    actsHtml("user", ts === undefined ? Date.now() : ts, !!(text || "").trim());
  vaAnhHong(div);
  chatAppend(div); scrollBottom(true);
}
// brain (tuỳ chọn): brain của HỘI THOẠI chứa tin này. Bỏ trống = brain đang chọn (tin mới).
// Truyền vào khi dựng lại tin CŨ, để ảnh trong tin phân giải theo đúng brain của nó thay vì
// brain đang chọn - nếu không thì mở hội thoại cũ ở brain khác là ảnh 404 rồi biến thành ô xám.
function appendJavisMessage(text, ts, brain) {
  const div = document.createElement("div");
  div.className = "msg msg-javis";
  div.innerHTML = `<div class="bubble">${markdownToHtml(text, brain)}</div>` +
    actsHtml("javis", ts === undefined ? Date.now() : ts, !!lastUserText().trim());
  chatAppend(div); scrollBottom();
  return div;
}
// Bong bóng LỖI. KHÔNG nhét icon vào appendJavisMessage: hàm đó chạy nội dung qua
// markdownToHtml, mà bộ render escape HTML - thẻ <svg> sẽ hiện thành chữ, và chữ nào
// escape sẵn trước khi truyền vào thì bị escape lần hai (user đọc ra "&quot;" giữa
// câu log). Nên phần chữ đi đúng đường markdown như mọi tin khác, icon gắn riêng vào
// bong bóng bằng HTML thật.
function appendJavisError(text) {
  const div = appendJavisMessage(text);
  const bubble = div.querySelector(".bubble");
  if (bubble) bubble.insertAdjacentHTML("afterbegin", ic("triangle-alert", { cls: "ic-warn" }) + " ");
  return div;
}
function createStreamingBubble() {
  const div = document.createElement("div");
  div.className = "msg msg-javis";
  div.innerHTML = `<div class="bubble"></div>` +
    actsHtml("javis", Date.now(), !!lastUserText().trim());
  chatAppend(div); scrollBottom();
  return div;
}
function markdownToHtml(text, brain) {
  // Render đầy đủ (markdown + tô màu code + artifact) nằm ở chat-render.js.
  if (typeof window.mdToHtml === "function") return window.mdToHtml(text, brain);
  // Fallback nếu chat-render.js chưa nạp: bộ render gọn cũ (không có artifact).
  const esc = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const safeHref = (x) => /^(https?:\/\/|mailto:|\/)/i.test((x || "").trim()) ? x : "";
  // 1) Tách & giữ code block ```...``` ra placeholder để không bị xử lý nhầm
  const blocks = [];
  text = text.replace(/```(?:\w+)?\n?([\s\S]*?)```/g, (_, code) => {
    blocks.push(`<div class="code-wrap"><button class="code-copy" type="button">⧉ Copy</button><pre class="code-block">${esc(code.replace(/\n$/, ""))}</pre></div>`);
    return ` B${blocks.length - 1} `;
  });

  // 2) Bảng markdown |a|b| với dòng phân cách |---|
  text = text.replace(
    /(^\|.+\|[ \t]*\n\|[ \t:|-]+\|[ \t]*\n(?:\|.*\|[ \t]*\n?)*)/gm,
    (tbl) => {
      const rows = tbl.trim().split("\n").filter(r => r.trim());
      const cells = r => r.replace(/^\||\|$/g, "").split("|").map(c => c.trim());
      const head = cells(rows[0]);
      const body = rows.slice(2).map(cells);
      const th = head.map(c => `<th>${esc(c)}</th>`).join("");
      const trs = body.map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join("")}</tr>`).join("");
      return ` T${blocks.push(`<table class="md-table"><thead><tr>${th}</tr></thead><tbody>${trs}</tbody></table>`) - 1} `;
    }
  );

  // 2b) Ảnh + link: giữ qua placeholder (NUL) để URL không bị escape. Đường dẫn vault -> /files/raw.
  const _fileUrl = (p) => `/files/raw?brain=${encodeURIComponent(brain || currentBrainPath())}&path=${encodeURIComponent((p || "").replace(/^\.?\//, ""))}`;
  const _resolveSrc = (s) => { s = (s || "").trim(); return /^(https?:|data:|blob:|\/)/i.test(s) ? s : _fileUrl(s); };
  const _imgHtml = (u, alt) => { const _h = safeHref(u); const _img = `<img class="chat-img" style="max-width:min(100%,440px);border-radius:8px;display:block;margin:6px 0;cursor:zoom-in" src="${esc(u)}" alt="${esc(alt || "")}" loading="lazy">`; return _h ? `<a href="${esc(_h)}" target="_blank" rel="noopener">${_img}</a>` : _img; };
  text = text.replace(/!\[\[([^\]|]+?)(?:\|[^\]]*)?\]\]/g, (_m, name) => ` B${blocks.push(_imgHtml(_resolveSrc(name.trim()), name.trim())) - 1} `);
  text = text.replace(/!\[([^\]]*)\]\(([^)\s]+)[^)]*\)/g, (_m, alt, src) => ` B${blocks.push(_imgHtml(_resolveSrc(src), alt)) - 1} `);
  text = text.replace(/\[([^\]]+)\]\(([^)\s]+)[^)]*\)/g, (_m, t, href) => { href = href.trim(); const u = /^(https?:|mailto:)/i.test(href) ? href : _resolveSrc(href); return ` B${blocks.push(`<a href="${esc(u)}" target="_blank" rel="noopener">${esc(t)}</a>`) - 1} `; });

  // 3) Phần còn lại: escape rồi áp inline + list + heading
  let html = esc(text)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`(.+?)`/g, "<code>$1</code>")
    .replace(/^#{2,6} (.+)$/gm, "<h3>$1</h3>")
    .replace(/^\s*[-*] (.+)$/gm, "<li>$1</li>")
    .replace(/^\s*\d+[.)] (.+)$/gm, "<li>$1</li>")
    .replace(/(<li>[\s\S]*?<\/li>\n?)+/g, m => `<ul>${m}</ul>`)
    .replace(/\n{2,}/g, "<br><br>")
    .replace(/\n/g, "<br>");

  // 4) Trả lại các block/table đã giữ
  html = html.replace(/ [BT](\d+) (?:<br>)?/g, (_, i) => blocks[+i]);
  return html;
}
function escapeHtml(t) { return t.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;").replace(/'/g,"&#39;"); }
// ---- Chip hoạt động trong transcript (thay #toolBar cũ nằm ngoài #chatArea nên
//      biến mất khi phóng to chat). Chip là 1 "bong bóng" 3 chấm nhún + dòng trạng thái
//      + đồng hồ đếm giây, luôn nằm CUỐI khung chat, đi theo cả chế độ zoom. ----
let activityEl = null, activityT0 = 0, activityTimer = null;
let waitRotTimer = null, waitRotSpoken = -1;
function stopWaitRotate() {
  if (waitRotTimer) { clearInterval(waitRotTimer); waitRotTimer = null; }
  waitRotSpoken = -1;
}
function speakWaitLine(text) {
  const t = savedSessionId ? turns[savedSessionId] : null;
  if (!voice || !voice.ttsEnabled || !text) return;
  // resumeMic:false — cắt filler cũ rồi đọc câu chờ mới, không mở mic giữa hai lần đọc
  // (barge-in sẽ nuốt luôn câu chờ / câu trả lời kế tiếp).
  try { voice.stopSpeaking({ resumeMic: false }); } catch (e) {}
  voice.enqueueSpeak(text);
  if (t) t.waitFiller = true;
}
// Thời lượng đọc được cho task dài: "45s" → "1m 56s" → "1h 30m 40s". Chủ repo báo (2026-08-24)
// việc nền chạy hàng chục phút mà đồng hồ đếm "1856s" thì không ai nhẩm ra là bao lâu.
function fmtElapsed(s) {
  if (s < 60) return s + "s";
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), giay = s % 60;
  return (h ? h + "h " + m + "m " : m + "m ") + giay + "s";
}
// Chip hoạt động cuối khung chat. THAM SỐ LÀ HTML, không phải chữ thuần: nhiều chỗ
// gọi kèm icon (Icons.msg) nên textContent sẽ in nguyên thẻ <svg ...> ra màn hình.
// Chữ từ server BẮT BUỘC đi qua escapeHtml trước khi truyền vào đây.
function showActivity(html) {
  if (!activityEl) {
    activityEl = document.createElement("div");
    activityEl.className = "msg msg-activity";
    activityEl.innerHTML =
      '<div class="act-bubble"><span class="act-dots"><i></i><i></i><i></i></span>' +
      '<span class="act-text"></span><span class="act-time"></span></div>';
    activityT0 = Date.now();
    activityTimer = setInterval(() => {
      if (!activityEl) return;
      const s = Math.floor((Date.now() - activityT0) / 1000);
      // 3s đầu khỏi hiện số cho đỡ rối; câu chậm (CLI/MCP) thì thấy rõ đã đợi bao lâu
      activityEl.querySelector(".act-time").textContent = s >= 3 ? fmtElapsed(s) : "";
    }, 1000);
  }
  activityEl.querySelector(".act-text").innerHTML = html || "Đang xử lý...";
  chatAppend(activityEl);   // re-append → luôn dưới cùng (kể cả dưới bubble đang stream)
  scrollBottom();
}
function startWaitRotate() {
  stopWaitRotate();
  const first = (window.JavisWait && window.JavisWait.first) || "Em làm ngay đây ạ!";
  showActivity(escapeHtml(first));
  const tick = function () {
    if (!activityEl || !window.JavisWait) return;
    const s = Math.floor((Date.now() - activityT0) / 1000);
    const idx = window.JavisWait.waitIndexAt(s);
    const line = window.JavisWait.waitLineAt(s);
    const el = activityEl.querySelector(".act-text");
    if (!el) return;
    if (el.getAttribute("data-wait") !== String(idx)) {
      el.setAttribute("data-wait", String(idx));
      el.textContent = line;
    }
    if (idx !== waitRotSpoken) {
      waitRotSpoken = idx;
      speakWaitLine(line);
    }
  };
  tick();
  waitRotTimer = setInterval(tick, 1000);
}
function hideActivity() {
  stopWaitRotate();
  if (activityTimer) { clearInterval(activityTimer); activityTimer = null; }
  if (activityEl && activityEl.parentNode) activityEl.parentNode.removeChild(activityEl);
  activityEl = null;
}
function setProcessing(s) { isProcessing = s; sendBtn.disabled = s; }

// ============================================
// Cuộn thông minh: chỉ tự cuộn khi user đang ở đáy; đang đọc lại phía trên thì
// KHÔNG giật xuống - hiện nút "↓ Tin mới" (sticky trong khung chat) để nhảy xuống.
// Nút được chèn lazy khi có tin đầu tiên → .transcript:empty::after vẫn hoạt động.
// ============================================
let stickBottom = true;
const newMsgBtn = document.createElement("button");
newMsgBtn.id = "newMsgBtn"; newMsgBtn.type = "button";
newMsgBtn.addEventListener("click", () => scrollBottom(true));

// Nút có HAI dạng, vì hai tình huống khác nhau:
//   - Chỉ đang cuộn lên đọc lại  -> nút tròn nhỏ chỉ có mũi tên, đủ để nhảy xuống đáy.
//   - Có tin MỚI tới lúc đang đọc -> nở ra thành "Tin mới" để báo là có cái đáng xuống xem.
// Trước đây chỉ có dạng thứ hai, mà nó lại chỉ hiện khi scrollBottom() được gọi (tức là khi
// có tin mới). Cuộn lên đọc lại một hội thoại dài rồi muốn quay xuống thì KHÔNG có nút nào,
// phải tự kéo tay hết cả khung - đúng chỗ chủ repo kêu mất thời gian.
const XUONG_ICON = (typeof ic === "function") ? ic("chevron-down") : "↓";
function veNutXuong(coTinMoi) {
  newMsgBtn.classList.toggle("has-new", !!coTinMoi);
  newMsgBtn.innerHTML = coTinMoi ? XUONG_ICON + " Tin mới" : XUONG_ICON;
  newMsgBtn.title = coTinMoi ? "Có tin mới - xuống cuối" : "Xuống cuối hội thoại";
  newMsgBtn.setAttribute("aria-label", newMsgBtn.title);
}
veNutXuong(false);

function chatAppend(el) {
  if (newMsgBtn.parentNode !== chatArea) chatArea.appendChild(newMsgBtn);
  chatArea.insertBefore(el, newMsgBtn);
}
// Ngưỡng 90px: coi như "đang ở đáy" nên vẫn tự cuộn theo tin mới, và không hiện nút.
function ganDay() {
  return chatArea.scrollHeight - chatArea.scrollTop - chatArea.clientHeight < 90;
}
function capNhatNutXuong() {
  if (!newMsgBtn.parentNode) return;             // chưa có tin nào thì chưa chèn nút
  if (stickBottom) { newMsgBtn.classList.remove("show"); veNutXuong(false); return; }
  newMsgBtn.classList.add("show");
}
chatArea.addEventListener("scroll", () => {
  stickBottom = ganDay();
  // Rời đáy là hiện nút NGAY, không chờ tin mới nào cả.
  capNhatNutXuong();
});
function scrollBottom(force) {
  if (force) stickBottom = true;
  if (stickBottom) {
    chatArea.scrollTop = chatArea.scrollHeight;
    newMsgBtn.classList.remove("show");
    veNutXuong(false);
  } else if (newMsgBtn.parentNode) {
    veNutXuong(true);                            // đang đọc phía trên mà có tin mới tới
    newMsgBtn.classList.add("show");
  }
}

// ============================================
// Copy code block / copy tin nhắn / xem thêm tin dài - event delegation
// (bubble re-render liên tục khi stream nên KHÔNG gắn handler từng nút)
// ============================================
function copyFallback(s) {   // HTTP LAN/VPS chưa https, hoặc clipboard API bị chặn quyền
  return new Promise((res) => {
    const ta = document.createElement("textarea");
    ta.value = s; ta.style.cssText = "position:fixed;opacity:0";
    document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); } catch (e) {}
    ta.remove(); res();
  });
}
function copyText(s) {
  if (navigator.clipboard && window.isSecureContext)
    return navigator.clipboard.writeText(s).catch(() => copyFallback(s));
  return copyFallback(s);
}
function flashCopied(btn, label) {
  const old = btn.textContent;
  btn.innerHTML = ic("check", { cls: "ic-ok" }) + " Đã copy";
  setTimeout(() => { btn.textContent = label || old; }, 1200);
}
// Bấm một nút trong hàng .msg-acts. Gửi lại / sửa lại đều lấy chữ GỐC của tin người
// dùng (dataset.text) chứ không đọc lại DOM, vì tin dài đang thu gọn và tin VMOS đã
// thành HTML. Gửi lại = một lượt MỚI ở cuối hội thoại, không xoá gì của lượt cũ.
function runMsgAct(btn) {
  const msgEl = btn.closest(".msg");
  if (!msgEl) return;
  const act = btn.dataset.act;
  if (act === "copy") {
    const b = msgEl.querySelector(".bubble");
    if (b) copyText(b.innerText).then(() => flashCopied(btn, "⧉"));
    return;
  }
  // Chi tin NGUOI DUNG mang nut gui lai / sua lai, nen chu goc luon nam ngay tren chinh no.
  // Truoc day con mot nhanh nguoc len tim tin nguoi dung gan nhat - do la duong cua nut "tra
  // loi lai cau hoi phia tren" o tin VMOS, da bo o 0.52.13.
  const text = msgEl.dataset.text || "";
  if (!text) return;
  if (act === "edit") {
    // Chỉ đổ chữ vào ô nhập, KHÔNG tự gửi - để anh sửa xong tự bấm gửi.
    chatInput.value = text;
    chatInput.style.height = "auto";
    chatInput.style.height = Math.min(chatInput.scrollHeight, 200) + "px";
    try { chatInput.focus(); chatInput.setSelectionRange(text.length, text.length); } catch (e) {}
    return;
  }
  if (act === "retry" && !isProcessing) sendMessage(text);
}
chatArea.addEventListener("click", (e) => {
  const t = e.target;
  const actBtn = t.closest && t.closest(".msg-act");
  if (actBtn) { runMsgAct(actBtn); return; }
  if (t.classList.contains("code-copy")) {
    const wrap = t.closest(".code-wrap");
    const pre = wrap && wrap.querySelector("pre");
    if (pre) copyText(pre.innerText).then(() => flashCopied(t, "⧉ Copy"));
  } else if (t.classList.contains("clamp-more")) {
    const u = t.closest(".bubble") && t.closest(".bubble").querySelector(".utext");
    if (u) { u.classList.toggle("clamped"); t.textContent = u.classList.contains("clamped") ? "Xem thêm" : "Thu gọn"; }
  }
});
// Điện thoại không có hover: chạm vào tin để bật/tắt hàng nút của đúng tin đó.
chatArea.addEventListener("click", (e) => {
  try { if (!window.matchMedia("(hover: none)").matches) return; } catch (err) { return; }
  if (!e.target.closest) return;
  if (e.target.closest(".msg-acts")) return;   // bấm chính nút thì đừng đóng hàng nút
  const msgEl = e.target.closest(".msg");
  chatArea.querySelectorAll(".msg.acts-on").forEach(m => { if (m !== msgEl) m.classList.remove("acts-on"); });
  if (msgEl) msgEl.classList.toggle("acts-on");
});
function compactToolLabel(toolName) {
  const raw = String(toolName || "").trim();
  let label = raw || "Tool", cat = "Tool";
  // CLI đôi khi gửi NGUYÊN câu lệnh đang chạy thay vì tên tool. Không đưa command/path dài
  // lên status bar: vừa rối, vừa làm min-content nới cả layout.
  if (/^(?:\/(?:usr\/)?bin\/)?(?:ba|z|k)?sh(?:\s|$)/i.test(raw)
      || /^(?:powershell|pwsh|cmd(?:\.exe)?)(?:\s|$)/i.test(raw)
      || /(?:^|__)(?:shell|exec)_command$/i.test(raw)
      || /^(?:run[-_]?command|execute[-_]?command)$/i.test(raw)) {
    return { label: "Terminal", cat: "Local" };
  }
  if (/^(?:view[-_]?file|read[-_]?file|read_file)$/i.test(raw)) {
    return { label: "Đọc file", cat: "Local" };
  }
  if (raw.includes("pos_")) { cat = "POS"; label = "Pancake POS"; }
  else if (/facebook|fb_/i.test(raw)) { cat = "Ads"; label = "Facebook"; }
  else if (/instagram|ig_/i.test(raw)) { cat = "Social"; label = "Instagram"; }
  else if (/youtube|yt_/i.test(raw)) { cat = "Social"; label = "YouTube"; }
  else if (/ga4|analytics/i.test(raw)) { cat = "Web"; label = "Analytics"; }
  else if (/Read|Grep|Glob|vault/i.test(raw)) { cat = "Local"; label = "Files/Vault"; }
  else if (raw.startsWith("mcp__")) {
    const p = raw.split("__");
    if (p.length >= 3) label = p[2].replace(/_/g, " ");
    cat = "MCP";
  }
  if (label.length > 48) label = label.slice(0, 47) + "…";
  return { label, cat };
}
// BA tool VỪA GỌI, mới nhất đứng đầu (0.49.3, chủ repo chốt).
//
// Bản cũ giữ tối đa 4 loại theo thứ tự LẦN ĐẦU thấy, nên tool gọi từ đầu phiên nằm lì ở đầu
// dải còn tool vừa chạy xong thì nấp ở cuối - đúng chỗ mắt ít nhìn nhất. Với một dải chỉ để
// LIẾC thì thứ tự phải là mới-nhất-trước, và ba mục là đủ: dải nằm ngang cạnh ô chọn model,
// thêm mục thứ tư là bắt đầu cắt chữ.
//
// Dựng lại cả danh sách từ mảng thay vì xáo DOM tại chỗ: cách này ngắn hơn và không có
// đường nào để thứ tự trên màn hình lệch khỏi thứ tự trong mảng.
const TRAN_TOOL_GAN_NHAT = 3;
let toolGanNhat = [];   // [{label, cat, raw}] - phần tử 0 là mới nhất
function veToolGanNhat(vuaGoi) {
  const list = document.getElementById("mcpList");
  if (!list) return;
  list.innerHTML = "";
  if (!toolGanNhat.length) {
    const em = document.createElement("div");
    em.className = "mcp-item dim";
    em.textContent = "Chưa gọi tool nào";
    list.appendChild(em);
    return;
  }
  toolGanNhat.forEach((t, i) => {
    const div = document.createElement("div");
    // Chỉ mục vừa gọi mới nháy vàng rồi về xanh - nhìn là biết ngay cái nào vừa chạy.
    div.className = "mcp-item " + (i === 0 && t.label === vuaGoi ? "loading" : "active");
    div.title = t.raw;
    div.insertAdjacentHTML("beforeend", `${ic("circle", { cls: "ic-fill ic-sm" })} ${escapeHtml(t.label)} `);
    const meta = document.createElement("span");
    meta.className = "mcp-kind";
    meta.textContent = `· ${t.cat}`;
    div.appendChild(meta);
    list.appendChild(div);
    if (div.classList.contains("loading")) {
      setTimeout(() => div.classList.replace("loading", "active"), 600);
    }
  });
}
function trackMCP(toolName) {
  const { label, cat } = compactToolLabel(toolName);
  // Gọi lại tool cũ = nó VỪA chạy, phải nhảy lên đầu chứ không giữ chỗ cũ.
  toolGanNhat = [{ label, cat, raw: String(toolName || label) }]
    .concat(toolGanNhat.filter((t) => t.label !== label))
    .slice(0, TRAN_TOOL_GAN_NHAT);
  veToolGanNhat(label);
}

// ============================================
// Knowledge graph (2D canvas)
// ============================================
const graphStats = document.getElementById("graphStats");
const graphSource = document.getElementById("graphSource");
let javisGraph = null;

let _lib2dPromise = null;
function _ensure2DLib() {               // force-graph + d3-force, self-hosted và không dùng WebGL
  if (window.ForceGraph) return Promise.resolve();
  if (_lib2dPromise) return _lib2dPromise;
  _lib2dPromise = new Promise((resolve) => {
    const s = document.createElement("script");
    s.src = "/static/vendor/force-graph-1.51.4.min.js";   // self-host: unpkg đo được ~0.7s trên đường boot
    s.onload = resolve; s.onerror = resolve;
    document.head.appendChild(s);
  });
  return _lib2dPromise;
}

async function initGraph() {
  const c2d = document.getElementById("graph2d");
  if (c2d) c2d.style.display = "block";   // "" sẽ rơi về CSS #graph2d{display:none} → bị ẩn
  await _ensure2DLib();
  if (!window.ForceGraph) { graphStats.innerHTML = ic("triangle-alert", { cls: "ic-warn" }) + " Lỗi tải thư viện đồ thị (kiểm tra mạng)"; return; }
  javisGraph = new JavisGraph(c2d);   // resize() gọi bên trong load()
  await reloadGraph();
}

// Click node trong graph → VMOS mở & thao tác note đó trong vault
window.onGraphNodeClick = (node) => {
  if (!node || !node.path) return;
  const brainRel = (node.path || "").split("/").slice(1).join("/") || node.path;   // bỏ đoạn gốc → path tương đối brain
  if (typeof window.JavisOpenNote === "function") window.JavisOpenNote(brainRel);   // mở editor cây (WYSIWYG + công cụ)
  else openNodePopup(node);   // dự phòng nếu editor cây chưa sẵn
};

// ============================================
// Popup đọc / sửa 1 node của graph. Node.path = "<tên thư mục gốc>/<đường dẫn>"; bỏ đoạn gốc
// để hợp path tương đối của /files. Đọc qua /files/read, lưu qua /files/write (như trang Tệp tin).
// ============================================
let _nodeModal = null;
function _ensureNodeModal() {
  if (_nodeModal) return _nodeModal;
  const css = `
    .node-modal{position:fixed;inset:0;z-index:600;display:none;align-items:center;justify-content:center;background:var(--scrim);backdrop-filter:blur(3px);padding:24px}
    .node-modal.open{display:flex}
    .node-card{width:min(820px,94vw);max-height:88vh;display:flex;flex-direction:column;background:var(--panel-solid);border:1px solid var(--border);border-radius:14px;box-shadow:0 24px 70px rgba(0,0,0,.6);overflow:hidden}
    .node-head{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:12px 14px;border-bottom:1px solid var(--border)}
    .node-title{font-family:var(--font);font-weight:700;font-size:16px;color:var(--text);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .node-actions{display:flex;align-items:center;gap:6px;flex:none}
    .nm-btn{background:var(--surface-2);border:1px solid var(--border);color:var(--text2);border-radius:8px;padding:5px 11px;cursor:pointer;font-size:13px;text-decoration:none;display:inline-block;white-space:nowrap}
    .nm-btn:hover{color:var(--accent);border-color:var(--accent)}
    .node-path{padding:6px 14px;font-size:12px;color:var(--text3);border-bottom:1px solid var(--border);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .node-body{flex:1 1 auto;min-height:0;display:flex}
    .node-body textarea{width:100%;min-height:56vh;flex:1;background:var(--field-bg);color:var(--text);border:none;outline:none;padding:14px;font:14px/1.6 ui-monospace,Consolas,monospace;resize:none}
    .node-msg{padding:22px;color:var(--text2);font-size:15px;line-height:1.6}`;
  const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
  const m = document.createElement("div");
  m.className = "node-modal"; m.id = "nodeModal";
  m.innerHTML =
    '<div class="node-card">' +
      '<div class="node-head">' +
        '<span class="node-title" id="nodeTitle"></span>' +
        '<span class="node-actions">' +
          '<a class="nm-btn" id="nodeOpenTab" target="_blank" rel="noopener">↗ Tab mới</a>' +
          '<button class="nm-btn" id="nodeSave" type="button">' + ic("save") + ' Lưu</button>' +
          '<button class="nm-btn" id="nodeCloseBtn" type="button">' + ic("x") + '</button>' +
        '</span>' +
      '</div>' +
      '<div class="node-path" id="nodePath"></div>' +
      '<div class="node-body" id="nodeBody"></div>' +
    '</div>';
  document.body.appendChild(m);
  m.addEventListener("click", (e) => { if (e.target === m) closeNodePopup(); });
  m.querySelector("#nodeCloseBtn").addEventListener("click", closeNodePopup);
  _nodeModal = m;
  return m;
}
function closeNodePopup() { if (_nodeModal) _nodeModal.classList.remove("open"); }
async function openNodePopup(node) {
  const m = _ensureNodeModal();
  const brain = currentBrainPath();
  const rel = (node.path || "").split("/").slice(1).join("/") || (node.path || "");
  m.querySelector("#nodeTitle").textContent = node.label || rel || "Note";
  m.querySelector("#nodePath").textContent = rel;
  const rawUrl = `/files/raw?brain=${encodeURIComponent(brain)}&path=${encodeURIComponent(rel)}`;
  m.querySelector("#nodeOpenTab").href = rawUrl;
  const body = m.querySelector("#nodeBody");
  const saveBtn = m.querySelector("#nodeSave");
  saveBtn.style.display = "none";
  body.innerHTML = '<div class="node-msg">Đang mở…</div>';
  m.classList.add("open");
  let d = {};
  try { d = await (await fetch(`/files/read?brain=${encodeURIComponent(brain)}&path=${encodeURIComponent(rel)}`)).json(); }
  catch (e) { body.innerHTML = `<div class="node-msg">Lỗi mở file: ${escapeHtml(String((e && e.message) || e))}</div>`; return; }
  if (!d || d.error || d.editable === false) {
    body.innerHTML = `<div class="node-msg">${escapeHtml((d && d.error) || "File này không sửa trực tiếp được.")} · <a href="${rawUrl}" target="_blank" style="color:var(--accent)">Mở trong tab mới</a></div>`;
    return;
  }
  body.innerHTML = '<textarea id="nodeText" spellcheck="false"></textarea>';
  body.querySelector("#nodeText").value = d.content || "";
  saveBtn.style.display = "";
  saveBtn.innerHTML = ic("save") + " Lưu";
  saveBtn.onclick = async () => {
    saveBtn.textContent = "Đang lưu…";
    const fd = new FormData();
    fd.append("brain", brain); fd.append("path", rel);
    fd.append("content", body.querySelector("#nodeText").value);
    let r = {};
    try { r = await (await fetch("/files/write", { method: "POST", body: fd })).json(); } catch (e) { r = { error: (e && e.message) || "lỗi" }; }
    saveBtn.innerHTML = (r && r.ok) ? ic("check", { cls: "ic-ok" }) + " Đã lưu" : ic("triangle-alert", { cls: "ic-warn" }) + " Lỗi";
    setTimeout(() => { saveBtn.innerHTML = ic("save") + " Lưu"; }, 1600);
  };
  setTimeout(() => { try { body.querySelector("#nodeText").focus(); } catch (e) {} }, 30);
}
async function reloadGraph() {
  if (!javisGraph) return;
  graphStats.textContent = "Đang tải...";
  const val = graphSource.value;
  const query = val.startsWith("path:")
    ? `path=${encodeURIComponent(val.slice(5))}`
    : `source=${val}`;
  try {
    const data = await javisGraph.load(query);
    const stats = data.stats || {};
    graphStats.textContent = `${stats.total_notes} note · ${stats.total_links} kết nối`;
    renderConceptLabels(data.categories || [], stats.total_notes || 0);
  } catch (e) { graphStats.textContent = "Lỗi: " + e.message; }
}
// Đổi brain → khung chat phải đổi theo brain (vụ Mac 0.9.230: transcript giữ nguyên phiên
// brain cũ, tưởng mất hội thoại, phải reload mới thấy). Nhớ phiên đang xem của TỪNG brain
// TRONG TRANG (cố ý không persist - giữ luật boot "mỗi lần tải trang là hội thoại mới"):
// sang brain lạ thì khung trắng, quay lại brain cũ thì mở lại đúng phiên đang xem từ server.
let _lastBrain = currentBrainPath();
const _viewByBrain = loadViewByBrain();   // brain -> session id (bền qua F5)
graphSource.addEventListener("change", () => {
  localStorage.setItem("javis.graphSource", graphSource.value);
  const nb = currentBrainPath();
  if (nb !== _lastBrain) {
    // 1) Chốt snapshot brain CŨ trước khi xoá khung (tránh mất / đè dữ liệu).
    try {
      const map = loadSessionMap();
      map[_lastBrain] = {
        convo: convo.slice(-200),
        sessionId: savedSessionId,
        brain: _lastBrain,
        savedAt: Date.now(),
      };
      saveSessionMap(map);
    } catch (e) {}
    if (savedSessionId) _viewByBrain[_lastBrain] = savedSessionId;
    saveViewByBrain(_viewByBrain);
    _lastBrain = nb;
    // 2) Xoá khung, không ghi rỗng vào localStorage.
    resetChatView({ skipPersist: true });
    // 3) Khôi phục đúng brain mới: ưu tiên snapshot local, rồi session id đã nhớ.
    const map2 = loadSessionMap();
    let snap = map2[nb];
    if (!snap) {
      for (const k of Object.keys(map2)) {
        if (sameBrain(k, nb)) { snap = map2[k]; break; }
      }
    }
    const wantId = (snap && snap.sessionId) || _viewByBrain[nb] || null;
    if (wantId) {
      openStoredSession(wantId).then(function (ok) {
        if (ok === false) {
          // id lệch brain → khung trống + persist slot mới
          persistSession();
        }
      });
    } else if (snap && Array.isArray(snap.convo) && snap.convo.length) {
      // Có bong bóng local nhưng chưa có session id (hiếm) → vẽ lại, không gọi server.
      convo = snap.convo.slice();
      savedSessionId = null;
      chatArea.innerHTML = "";
      convo.forEach((t, i) => {
        if (t.role === "user") { appendUserMessage(t.text, t.atts || [], t.ts || 0); return; }
        const el = appendJavisMessage(t.text, t.ts || 0, t.brain || snap.brain);
        if (t.ask) window.JavisAsk.render(el, t.ask, i === convo.length - 1);
      });
      if (convo.length) scrollBottom(true);
      persistSession();
      notifySessions();
    } else {
      persistSession(); // slot trống cho brain mới
    }
  }
  reloadGraph();
  connectGraphWatch();   // theo dõi realtime trên nguồn mới
  loadMemStats();   // bộ nhớ theo vault → đổi vault thì đổi số ký ức
  loadBrainStats(); // agent/skill/workflow theo vault
  checkVault();     // kiểm tra cấu trúc vault mới chọn
});

// ============================================
// Realtime graph watch - node mọc lên khi brain sinh note mới
// ============================================
let graphWs = null;
let graphWatchReconnect = null;
function connectGraphWatch() {
  if (graphWs) { try { graphWs.onclose = null; graphWs.close(); } catch (e) {} graphWs = null; }
  clearTimeout(graphWatchReconnect);
  const val = graphSource.value;
  const q = val.startsWith("path:")
    ? `path=${encodeURIComponent(val.slice(5))}`
    : `source=${encodeURIComponent(val)}`;
  graphWs = new WebSocket(`${WS_ORIGIN}/ws/graph?${q}`);
  graphWs.onmessage = (e) => {
    let m; try { m = JSON.parse(e.data); } catch (_) { return; }
    if (m.type !== "graph_add" || !javisGraph) return;
    const r = javisGraph.addOrUpdate(m.node, m.linkTargets, m.isNew);
    if (r && (r.created || m.isNew)) {
      const s = javisGraph.nodeStats();
      graphStats.textContent = `${s.nodes} note · ${s.links} kết nối`;
      // Nháy nhẹ nhãn để báo có note mới sinh ra
      graphStats.classList.add("pulse");
      setTimeout(() => graphStats.classList.remove("pulse"), 700);
    }
    // Brain Flow: particle + vault pulse + intel
    try {
      const path = (m.node && (m.node.path || m.node.id)) || "";
      if (path && window.javisPulseVault) window.javisPulseVault(path);
      window.dispatchEvent(new CustomEvent("javis-graph-add", { detail: { path: path, node: m.node, isNew: !!(r && r.created) } }));
    } catch (_) {}
  };
  graphWs.onclose = () => {
    graphWatchReconnect = setTimeout(connectGraphWatch, 3000);
  };
  graphWs.onerror = () => { try { graphWs.close(); } catch (e) {} };
}

// ============================================
// Kiểm tra cấu trúc vault (Phase 1)
// ============================================
const vaultBanner = document.getElementById("vaultBanner");
const vbText = document.getElementById("vbText");
const vbInit = document.getElementById("vbInit");

async function checkVault() {
  try {
    const d = await (await fetch(`/vault/check?brain=${encodeURIComponent(currentBrainPath())}`)).json();
    if (d.ok && d.missing === 0) {
      vaultBanner.classList.remove("show");
    } else {
      const miss = d.items.filter(i => !i.present).map(i => i.label).join(", ");
      vbText.textContent = d.ok
        ? `Vault chạy được, nhưng thiếu: ${miss}.`
        : `Cấu trúc vault chưa chuẩn cho VMOS - thiếu: ${miss}.`;
      vaultBanner.classList.add("show");
    }
  } catch (e) {}
}

vbInit.addEventListener("click", async () => {
  vbInit.disabled = true;
  const old = vbInit.textContent;
  vbInit.textContent = "Đang tạo...";
  try {
    const fd = new FormData();
    fd.append("brain", currentBrainPath());
    const d = await (await fetch("/vault/init", { method: "POST", body: fd })).json();
    if (d.ok) {
      vbText.innerHTML = `${ic("check", { cls: "ic-ok" })} Đã tạo: ${escapeHtml((d.created || []).join(", ") || "(đã đủ)")}`;
      vbInit.style.display = "none";
      setTimeout(() => { vaultBanner.classList.remove("show"); vbInit.style.display = ""; checkVault(); }, 2500);
    }
  } catch (e) {}
  vbInit.textContent = old;
  vbInit.disabled = false;
});

document.getElementById("vbClose").addEventListener("click", () => vaultBanner.classList.remove("show"));

// Đổi tông: bảng màu danh mục đổi theo, mà chữ "% Vault" đã gắn màu inline lúc dựng
// nên phải tô lại, không thì nhãn giữ màu rực của tông tối và nhợt hẳn trên giấy.
// graph.js bắn "javis-catcolors-change" SAU khi đã hoán bảng.
window.addEventListener("javis-catcolors-change", function repaintConceptLabels() {
  const map = window.__javisCatMap || {};
  document.querySelectorAll("#conceptLabels .concept-label").forEach(div => {
    const fire = div.querySelector(".cl-fire");
    const col = map[div.dataset.cat || ""];
    if (fire && col) fire.style.color = col;
  });
});

// Nhãn concept (HUD brain-region) quanh orb - số liệu THẬT
//
// Nhớ lại danh mục lần vẽ gần nhất để xoay ngang/dọc điện thoại còn rải lại được: số nhãn và
// bán kính phụ thuộc BỀ NGANG khoang não, mà hàm này vốn chỉ chạy lúc nạp đồ thị.
let _catsCache = null;

function renderConceptLabels(categories, total) {
  const container = document.getElementById("conceptLabels");
  container.innerHTML = "";
  if (categories) _catsCache = { categories: categories, total: total };
  if (!categories || !categories.length) return;
  const denom = total || categories.reduce((s, c) => s + c.count, 0);

  // Khoang não hẹp (điện thoại) chỉ cao khoảng 228px và rộng 390px. Rải đủ 8 nhãn cỡ desktop
  // vào đó thì nhãn phủ kín khung, tên dài ("BRAIN DEFAULT") tràn hẳn ra ngoài mép phải, và
  // đồ thị - thứ duy nhất đáng nhìn ở đây - bị dồn vào một cục giữa màn. Chủ repo chụp lại
  // đúng cảnh đó. Hẹp thì rải 4 nhãn ở bốn góc và kéo bán kính vào trong mép.
  const host = container.parentElement;
  const pw = (host && host.clientWidth) || window.innerWidth || 900;
  const ph = (host && host.clientHeight) || 600;
  const hep = pw < 620 || ph < 320;
  const n = Math.min(categories.length, hep ? 4 : 8);
  const rx = hep ? 33 : 40;
  const ry = hep ? 34 : 32;
  const cy = hep ? 44 : 45;
  // Rải nhãn theo cung HỞ ĐÁY: chừa khe dưới-giữa cho "SẴN SÀNG" + dải số liệu
  // → không bao giờ có nhãn nằm chính giữa-đáy đè lên chữ trạng thái.
  const gap = ((hep ? 104 : 76) * Math.PI) / 180;   // khe trống ở đáy (hẹp thì chừa rộng hơn)
  const sweep = Math.PI * 2 - gap;           // cung còn lại để rải nhãn
  const start = Math.PI / 2 + gap / 2;       // bắt đầu ở đáy-trái, đi qua đỉnh tới đáy-phải
  for (let i = 0; i < n; i++) {
    const c = categories[i];
    const frac = n === 1 ? 0.5 : i / (n - 1);
    const angle = start + frac * sweep;
    const x = 50 + Math.cos(angle) * rx;
    const y = cy + Math.sin(angle) * ry;
    const share = denom ? Math.round((c.count / denom) * 100) : 0;
    const div = document.createElement("div");
    div.className = "concept-label";
    div.style.left = x + "%";
    div.style.top = y + "%";
    // Tô chữ "% Vault" đúng màu node của thư mục đó (lấy từ bảng màu danh mục của đồ thị) → dễ nhận màu nào của folder nào.
    // Nhớ luôn catKey trên node để đổi tông còn tô lại được (xem repaintConceptLabels).
    const catKey = c.name.replace(/^\d+\s*[-_.]\s*/, "").trim().toLowerCase();
    const catCol = (window.__javisCatMap || {})[catKey];
    div.dataset.cat = catKey;
    div.innerHTML = `<div class="cl-name">${escapeHtml(c.name.toUpperCase())}</div>` +
      `<div class="cl-meta">${c.count} note · <span class="cl-fire"${catCol ? ` style="color:${catCol}"` : ""}>${share}% Vault</span></div>`;
    // Bấm nhãn danh mục → rọi sáng đúng cụm đó trong đồ thị.
    div.style.cursor = "pointer";
    div.title = "Bấm để rọi sáng cụm " + c.name;
    div.onclick = () => {
      const g = window.__javisGraph;
      if (!g || typeof g.spotlightCategory !== "function") return;
      const key = c.name.replace(/^\d+\s*[-_.]\s*/, "").trim().toLowerCase();
      const on = g._catFilter === key;
      g.spotlightCategory(on ? null : c.name);
      container.querySelectorAll(".concept-label").forEach(d => d.classList.remove("cl-active"));
      if (!on) div.classList.add("cl-active");
    };
    container.appendChild(div);
    setTimeout(() => div.classList.add("show"), 120 + i * 110);
  }
}

// Xoay ngang/dọc điện thoại, hoặc bung/thu khoang não: số nhãn và bán kính đổi theo bề ngang
// nên phải rải lại. Chống dội bằng debounce - resize bắn hàng chục lần mỗi giây.
let _catsT = null;
window.addEventListener("resize", () => {
  if (_catsT) clearTimeout(_catsT);
  _catsT = setTimeout(() => {
    if (_catsCache) renderConceptLabels(_catsCache.categories, _catsCache.total);
  }, 220);
});

// Brain folder tùy chọn - lưu localStorage, hiện trong dropdown.
//
// Thẻ <option> chỉ nhận CHỮ, không nhận SVG, nên đây là chỗ duy nhất trong
// dashboard không dùng được icon. Phân biệt "thư mục ngoài" với brain thật bằng
// <optgroup> - cách gốc của HTML, hiển thị đúng trên mọi máy và vẫn giữ trọn
// thông tin mà trước đây icon thư mục đang mang.
function loadCustomBrains() {
  const brains = JSON.parse(localStorage.getItem("javis.brains") || "[]");
  // Xóa nhóm + option cũ
  const oldGrp = graphSource.querySelector('optgroup[data-custom-group]');
  if (oldGrp) oldGrp.remove();
  [...graphSource.querySelectorAll("option[data-custom]")].forEach(o => o.remove());
  if (!brains.length) return;
  const grp = document.createElement("optgroup");
  grp.label = "Thư mục ngoài";
  grp.dataset.customGroup = "1";
  brains.forEach(b => {
    const opt = document.createElement("option");
    opt.value = "path:" + b.path;
    opt.textContent = b.name;
    opt.dataset.custom = "1";
    grp.appendChild(opt);
  });
  graphSource.appendChild(grp);
}
function addCustomBrain(path) {
  const brains = JSON.parse(localStorage.getItem("javis.brains") || "[]");
  if (brains.some(b => b.path === path)) return;
  const name = path.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || path;
  brains.push({ name, path });
  localStorage.setItem("javis.brains", JSON.stringify(brains));
  loadCustomBrains();
}
loadCustomBrains();
// Khôi phục folder đã chọn lần trước (mặc định: brain)
(function restoreGraphSource() {
  const saved = localStorage.getItem("javis.graphSource");
  if (saved && [...graphSource.options].some(o => o.value === saved)) {
    graphSource.value = saved;
  } else {
    graphSource.value = "brain";
  }
})();

// ============================================
// Folder picker modal
// ============================================
const folderModal = document.getElementById("folderModal");
const fmList = document.getElementById("fmList");
const fmPath = document.getElementById("fmPath");
const fmHint = document.getElementById("fmHint");
let fmCurrent = "";

async function fmBrowse(path) {
  fmHint.textContent = "Đang tải...";
  try {
    const res = await fetch(`/browse?path=${encodeURIComponent(path || "")}`);
    const data = await res.json();
    fmCurrent = data.path || "";
    fmPath.textContent = fmCurrent || "Ổ đĩa";
    fmList.innerHTML = "";
    if (data.parent !== null && data.parent !== undefined) {
      const up = document.createElement("div");
      up.className = "fm-row up";
      up.innerHTML = `<span class="fm-name">${ic("arrow-up")} .. (lên trên)</span>`;
      up.onclick = () => fmBrowse(data.parent);
      fmList.appendChild(up);
    }
    (data.dirs || []).forEach(d => {
      const row = document.createElement("div");
      row.className = "fm-row";
      const mdBadge = d.md ? `<span class="fm-md">${d.md} .md</span>` : "";
      row.innerHTML = `<span class="fm-name">${ic("folder")} ${escapeHtml(d.name)}</span>${mdBadge}`;
      row.onclick = () => fmBrowse(d.path);
      fmList.appendChild(row);
    });
    fmHint.textContent = data.here_md ? `${data.here_md} file .md ở đây` : (data.error || "Chọn folder chứa ghi chú");
  } catch (e) {
    fmHint.textContent = "Lỗi: " + e.message;
  }
}

document.getElementById("pickFolderBtn").addEventListener("click", () => {
  folderModal.classList.add("open");
  fmBrowse("");
});
document.getElementById("fmClose").addEventListener("click", () => folderModal.classList.remove("open"));
folderModal.addEventListener("click", (e) => { if (e.target === folderModal) folderModal.classList.remove("open"); });
document.getElementById("fmUse").addEventListener("click", () => {
  if (!fmCurrent) return;
  addCustomBrain(fmCurrent);
  graphSource.value = "path:" + fmCurrent;
  localStorage.setItem("javis.graphSource", graphSource.value);
  folderModal.classList.remove("open");
  reloadGraph();
});
window.addEventListener("resize", () => { if (javisGraph) javisGraph.resize(); });

let _stopBtnTick = 0;
function pumpAudioLevel() {
  if (javisGraph) javisGraph.setLevel(voice.getLevel());
  // Cập nhật hiển thị nút stop ~6 lần/giây (theo dõi cả lúc VMOS đang đọc)
  if ((_stopBtnTick++ % 10) === 0) {
    updateStopBtn();
    // Đọc xong cả hàng đợi (gồm các bước trung gian) → trả orb về nghỉ.
    // Hands-free thì để vòng lặp nghe-lại tự chuyển sang trạng thái ĐANG NGHE.
    if (!isProcessing && !handsFree && !voice.isSpeaking() && orbState.classList.contains("speaking")) {
      setOrbState("", "SẴN SÀNG");
    }
  }
  requestAnimationFrame(pumpAudioLevel);
}
stopBtn.addEventListener("click", stopCurrent);

// ============================================
// Starfield nebula - nền vũ trụ, sáng theo nhịp giọng nói
// ============================================
let _thinkingActive = false;

// Hai bảng màu nền não. Tông TỐI là vũ trụ: sao trắng cộng sáng trên nền đen.
// Tông SÁNG là giấy: cùng bố cục (quầng giữa, lưới sàn, hạt rải) nhưng vẽ bằng
// MỰC SẪM chồng thường lên giấy ngà. Không đảo màu được - "lighter" trên nền
// trắng cho ra trắng bệt, còn sao trắng thì biến mất hẳn.
const SKY_DARK = {
  stars: ["#ffffff", "#b8e8ff", "#9ee8e0", "#c9d4ff"],
  starOp: "lighter",          // cộng sáng: sao chồng nhau càng rực
  starMax: 0.85,
  haloIn: [62, 224, 214],     // quầng giữa - thở theo giọng nói
  haloMid: [40, 90, 180],
  haloOut: "rgba(6,8,16,0)",
  haloBase: 0.10, haloGain: 0.12,
  grid: [80, 180, 220], gridBase: 0.13, gridGain: 0.10,
  ring: [62, 224, 214], ringGain: 1,
};
const SKY_LIGHT = {
  // Hạt bụi giấy: xám teal và xám ice, đủ sẫm để thấy mà không thành vết bẩn.
  stars: ["#7a8aa0", "#8a9ab0", "#6e8898", "#7e8694"],
  starOp: "source-over",      // trên giấy phải chồng thường, không cộng sáng
  starMax: 0.42,
  haloIn: [13, 148, 136],
  haloMid: [59, 107, 255],
  haloOut: "rgba(255,255,255,0)",
  haloBase: 0.05, haloGain: 0.07,
  grid: [70, 110, 150], gridBase: 0.13, gridGain: 0.08,
  ring: [13, 148, 136], ringGain: 1.5,
};

const SKY_NEON = {
  stars: ["#5ce1ff", "#ff2bd6", "#ff7a59", "#ffffff"],
  starOp: "lighter",
  starMax: 0.92,
  haloIn: [92, 225, 255],
  haloMid: [255, 43, 214],
  haloOut: "rgba(4,9,26,0)",
  haloBase: 0.12, haloGain: 0.14,
  grid: [92, 225, 255], gridBase: 0.16, gridGain: 0.12,
  ring: [255, 122, 89], ringGain: 1.1,
};

function initStarfield() {
  const cv = document.getElementById("starfield");
  if (!cv) return;
  const ctx = cv.getContext("2d");
  let stars = [];
  let sky = SKY_DARK;
  let cssW = 0, cssH = 0, dpr = 1, lastDraw = 0;
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

  function paintStars() {
    // Giữ nguyên vị trí/nhịp nháy, chỉ thay màu → đổi tông không làm nền "nhảy".
    stars.forEach(s => { s.c = sky.stars[s.ci % sky.stars.length]; });
  }

  function resize() {
    const rect = cv.parentElement.getBoundingClientRect();
    cssW = Math.round(rect.width);
    cssH = Math.round(rect.height);
    // Canvas cỡ CSS bị trình duyệt kéo giãn trên màn HiDPI → lưới, sao và quầng đều mờ.
    // Giới hạn 1.5 để lấy lại độ nét mà không nhân 4-9 lần chi phí vẽ như DPR 2-3 nguyên bản.
    dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    cv.width = Math.max(1, Math.round(cssW * dpr));
    cv.height = Math.max(1, Math.round(cssH * dpr));
    cv.style.width = cssW + "px";
    cv.style.height = cssH + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    // Ít sao + rải đều, mờ - không tạo cụm lạc
    const count = Math.max(40, Math.floor((cssW * cssH) / 16000));
    stars = Array.from({ length: count }, () => ({
      x: Math.random() * cssW,
      y: Math.random() * cssH,
      r: Math.random() * 1.0 + 0.2,
      tw: Math.random() * Math.PI * 2,
      sp: Math.random() * 0.04 + 0.006,
      ci: Math.floor(Math.random() * 4),
      c: "#ffffff",
    }));
    paintStars();
  }
  resize();
  window.addEventListener("resize", resize);
  // Nghe thẳng sự kiện thay vì javisTheme.on(): hàm này có thể chạy trước khi theme.js
  // kịp dựng window.javisTheme, khi đó đăng ký sẽ hụt im lặng và nền kẹt ở bảng tối.
  function syncSky(theme) {
    sky = theme === "light" ? SKY_LIGHT : theme === "neon" ? SKY_NEON : SKY_DARK;
    paintStars();
  }
  function _skyTheme() {
    var a = document.documentElement.getAttribute("data-theme");
    if (a === "light" || a === "neon") return a;
    return "dark";
  }
  window.addEventListener("javis-theme-change", e => {
    var th = (e && e.detail && e.detail.theme) || _skyTheme();
    syncSky(th);
  });
  syncSky(_skyTheme());

  function draw(now) {
    requestAnimationFrame(draw);
    if (document.hidden) return;
    // Nền 2D từng tự dựng gradient + grid ở 60 FPS dù não đứng yên. 15 FPS lúc nghỉ vẫn
    // đủ cho sao nhấp nháy chậm; khi có giọng/đang nghĩ nâng lên 30 FPS.
    const lvl = voice.getLevel();
    const interval = (lvl > 0.01 || _thinkingActive) ? 33 : 66;
    if (now && now - lastDraw < interval) return;
    lastDraw = now || 0;
    // Tự đo lại kích thước (sửa lỗi nền dồn 1 góc khi layout chưa xong lúc boot)
    const rect = cv.parentElement.getBoundingClientRect();
    const pw = Math.round(rect.width), ph = Math.round(rect.height);
    if (pw > 0 && (cssW !== pw || cssH !== ph)) resize();
    if (!cssW) return;
    ctx.clearRect(0, 0, cssW, cssH);

    // Quầng ở TRUNG TÂM - phồng nhẹ theo giọng
    const cx = cssW / 2, cy = cssH / 2;
    const rr = Math.min(cssW, cssH) * (0.6 + lvl * 0.15);
    const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, rr);
    const a = sky.haloBase + lvl * sky.haloGain;
    g.addColorStop(0, rgba(sky.haloIn, a));
    g.addColorStop(0.5, rgba(sky.haloMid, a * 0.4));
    g.addColorStop(1, sky.haloOut);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, cssW, cssH);

    // Grid floor phối cảnh (HUD command center) - đáy màn hình.
    // Khoang não thấp (điện thoại: ~228px) thì 28% cuối là 64px sàn lưới đè lên đúng chỗ đồ
    // thị cần. Panel càng thấp thì đẩy chân trời càng xuống - vẫn còn cảm giác chiều sâu,
    // nhưng không cướp chỗ của thứ người dùng thật sự muốn nhìn.
    const horizonY = cssH * (cssH < 320 ? 0.86 : 0.72);
    const vpX = cssW / 2;
    ctx.strokeStyle = rgba(sky.grid, sky.gridBase + lvl * sky.gridGain);
    ctx.lineWidth = 1;
    const cols = 18;
    for (let i = 0; i <= cols; i++) {
      const fx = (i / cols) * cssW;
      ctx.beginPath(); ctx.moveTo(fx, cssH); ctx.lineTo(vpX, horizonY); ctx.stroke();
    }
    const rows = 9;
    for (let j = 1; j <= rows; j++) {
      const t = j / rows;
      const y = horizonY + (cssH - horizonY) * (t * t);
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(cssW, y); ctx.stroke();
    }

    // Sóng nơron khi đang suy nghĩ - vòng lan toả CHẬM, dịu (bỏ tia nhấp nháy cho đỡ rối)
    if (_thinkingActive) {
      const now = Date.now();
      const ringCount = 2;
      for (let i = 0; i < ringCount; i++) {
        const phase = ((now / 1700) + i / ringCount) % 1;
        const r = phase * Math.min(cssW, cssH) * 0.5;
        const alpha = (1 - phase) * 0.15 * sky.ringGain;
        ctx.strokeStyle = rgba(sky.ring, alpha);
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // Sao mờ rải đều (tông sáng: hạt bụi giấy)
    ctx.globalCompositeOperation = sky.starOp;
    stars.forEach(s => {
      s.tw += s.sp;
      const tw = (Math.sin(s.tw) * 0.35 + 0.45) * (1 + lvl * 0.6);
      ctx.globalAlpha = Math.min(sky.starMax, tw);
      ctx.fillStyle = s.c;
      ctx.beginPath();
      ctx.arc(s.x, s.y, s.r, 0, Math.PI * 2);
      ctx.fill();
    });
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = "source-over";
  }
  draw();
}

// ============================================
// Bộ nhớ dài hạn / Tự học
// ============================================
const learnBtn = document.getElementById("learnBtn");
const memResult = document.getElementById("memResult");
const memCount = document.getElementById("memCount");
const autoLearnToggle = document.getElementById("autoLearnToggle");

let reflecting = false;
let turnsSinceReflect = 0;
const AUTO_LEARN_EVERY = 6;   // tự học sau mỗi 6 lượt hội thoại

// Khôi phục cài đặt tự học
let autoLearn = localStorage.getItem("javis.autoLearn") !== "off";
if (autoLearnToggle) {
  autoLearnToggle.checked = autoLearn;
  autoLearnToggle.addEventListener("change", () => {
    autoLearn = autoLearnToggle.checked;
    localStorage.setItem("javis.autoLearn", autoLearn ? "on" : "off");
  });
}

async function loadMemStats() {
  if (!memCount) return;   // panel học cũ đã gỡ khỏi index.html (thay bằng trang Tự học)
  try {
    const d = await (await fetch(`/memory/stats?brain=${encodeURIComponent(currentBrainPath())}`)).json();
    memCount.textContent = d.facts ?? 0;
  } catch (e) {}
}

// ============================================
// Lớp Agentic - số agent / skill / workflow ở đáy graph
// ============================================
function _setStat(id, n) {
  const el = document.getElementById(id);
  if (!el) return;
  const prev = parseInt(el.textContent, 10);
  el.textContent = n;
  if (!isNaN(prev) && n > prev) {   // có cái mới → nảy số
    el.classList.remove("bump"); void el.offsetWidth; el.classList.add("bump");
  }
}
async function loadBrainStats() {
  const b = encodeURIComponent(currentBrainPath());
  try {
    const [a, s, w] = await Promise.all([
      fetch(`/agents?brain=${b}`).then(r => r.json()).catch(() => ({})),
      fetch(`/skills?brain=${b}`).then(r => r.json()).catch(() => ({})),
      fetch(`/workflows?brain=${b}`).then(r => r.json()).catch(() => ({})),
    ]);
    _setStat("statAgents", (a.agents || []).length);
    _setStat("statSkills", (s.skills || []).length);
    _setStat("statWorkflows", (w.workflows || []).length);
  } catch (e) {}
}
window.loadBrainStats = loadBrainStats;   // Studio gọi lại sau khi tạo/xoá

document.querySelectorAll(".bstat").forEach(btn =>
  btn.addEventListener("click", () => {
    if (window.openStudio) window.openStudio(btn.dataset.tab);
  }));

async function doReflect(auto) {
  if (reflecting) return;
  reflecting = true;
  turnsSinceReflect = 0;
  if (!auto && learnBtn) { learnBtn.disabled = true; learnBtn.innerHTML = ic("brain") + " Đang học..."; }
  if (memResult) memResult.innerHTML = auto ? ic("brain") + " Đang tự học nền..." : "VMOS đang đọc lại hội thoại và rút ra ký ức...";
  try {
    const fd = new FormData();
    fd.append("brain", currentBrainPath());
    const d = await (await fetch("/reflect", { method: "POST", body: fd })).json();
    if (d.ok) {
      if (memResult) memResult.innerHTML = (auto ? ic("brain") + " Tự học: " : "") + escapeHtml(d.summary || "Đã học xong.");
      if (d.facts != null && memCount) memCount.textContent = d.facts;
    } else {
      if (memResult) memResult.innerHTML = ic("triangle-alert", { cls: "ic-warn" }) + " " + escapeHtml(d.error || "Học thất bại");
    }
  } catch (e) {
    if (memResult) memResult.innerHTML = ic("triangle-alert", { cls: "ic-warn" }) + " Lỗi mạng";
  } finally {
    reflecting = false;
    if (!auto && learnBtn) { learnBtn.innerHTML = ic("brain") + " Học từ hội thoại"; learnBtn.disabled = false; }
  }
}

// Panel học cũ đã gỡ khỏi index.html → learnBtn có thể null (trang Tự học + engine learn.py thay thế)
if (learnBtn) learnBtn.addEventListener("click", () => doReflect(false));

// Tự học định kỳ trong phiên dài - gọi sau mỗi N lượt.
// Chỉ chạy khi panel cũ còn tồn tại; không có panel = đã chuyển sang engine tự học
// server-side (learn.py enqueue theo lượt) → không spawn /reflect ngầm nữa.
function maybeAutoLearn() {
  if (!learnBtn) return;
  turnsSinceReflect++;
  if (autoLearn && !reflecting && turnsSinceReflect >= AUTO_LEARN_EVERY) {
    doReflect(true);
  }
}

// ============================================
// File đính kèm → lưu vào Sources
// ============================================
let pendingAttachments = [];
const attachBar = document.getElementById("attachBar");
const fileInput = document.getElementById("fileInput");
const dropOverlay = document.getElementById("dropOverlay");

// ---- File đang mở trong trình sửa, GHIM vào khung chat ----
// Khác đính kèm ở hai điểm: (1) không mất sau khi gửi - nó là "file đầu vào" của cả cuộc
// trò chuyện, mở file nào thì làm việc trên file đó; (2) không upload gì cả, chỉ trỏ tới
// file có sẵn trong brain. Mở file khác thì thay chỗ, bấm nút đóng trên chip thì bỏ ghim.
let pinnedNote = null;      // {name, rel, abs, brain, sessionId}
const PIN_KEY = "javis.pinnedNote";

function pinThuocPhienDangXem() {
  if (!pinnedNote) return false;
  if (!pinnedNote.sessionId) return true;
  return pinnedNote.sessionId === savedSessionId;
}

function _pinSave() {
  try {
    if (pinnedNote) localStorage.setItem(PIN_KEY, JSON.stringify(pinnedNote));
    else localStorage.removeItem(PIN_KEY);
  } catch (e) {}
}
function _pinRestore() {
  try {
    const raw = localStorage.getItem(PIN_KEY);
    const p = raw ? JSON.parse(raw) : null;
    // Ghim của brain khác là ghim lạc - file không nằm trong brain đang mở nữa.
    if (p && p.abs && p.brain === currentBrainPath()) pinnedNote = p;
  } catch (e) {}
}

// Dòng nhắc ngay dưới các chip (vd "có file chưa tải lên được"). Tự xoá ở lần gỡ file hay
// tải file mới kế tiếp.
let attachNote = "";
function renderChips() {
  attachBar.classList.toggle("has-items", pendingAttachments.length > 0 || pinThuocPhienDangXem() || !!attachNote);
  attachBar.innerHTML = "";
  if (pinThuocPhienDangXem()) {
    const chip = document.createElement("div");
    chip.className = "attach-chip pinned";
    chip.setAttribute("role", "button");
    chip.tabIndex = 0;
    chip.title = `${pinnedNote.abs}\nJavis đang làm việc trên file này - bấm để mở lại trong trình sửa`;
    chip.innerHTML = `<div class="chip-ico">${ic("file-text")}</div>`
      + `<div class="chip-info"><span class="chip-name">${escapeHtml(pinnedNote.name)}</span>`
      + `<span class="chip-meta">đang mở - bấm để sửa tiếp</span></div>`
      + `<span class="chip-edit" aria-hidden="true">${ic("pen-line")}</span>`
      + `<button class="chip-x" data-unpin="1" title="Bỏ ghim file">${ic("x")}</button>`;
    // Bấm vào chip = quay lại đúng chỗ đang sửa. Nút X nằm trong chip nên phải loại nó ra,
    // không thì bỏ ghim xong lại mở file vừa bỏ ra.
    chip.addEventListener("click", (e) => {
      if (e.target.closest && e.target.closest(".chip-x")) return;
      reopenPinnedNote();
    });
    chip.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== " ") return;
      e.preventDefault();
      reopenPinnedNote();
    });
    attachBar.appendChild(chip);
  }
  pendingAttachments.forEach((a, i) => {
    const chip = document.createElement("div");
    chip.className = "attach-chip" + (a.uploading ? " uploading" : "") + (a.kind === "folder" ? " folder" : "") + (a.loi ? " loi" : "");
    // Ảnh vừa dán/chọn cũng phải BẤM PHÓNG TO được ngay ở thanh đính kèm - trước đây ô này
    // là ảnh chết, muốn xem cho rõ phải gửi đi rồi mở lại. Ưu tiên URL trên máy chủ (tải xong),
    // lúc còn đang tải thì tạm dùng blob để không phải chờ mới thấy hình.
    const _tUrl = a.kind === "image" ? (a.url || a.preview || "") : "";
    const _ico = a.kind === "folder" ? "folder-open" : "file-text";
    const thumb = _tUrl
      ? `<a class="jv-img-link chip-thumb" href="${escapeHtml(_tUrl)}"`
        + ` data-img-ten="${escapeHtml(a.name || "")}" target="_blank"`
        + ` rel="noopener" data-i18n-title="chat.att_zoom"`
        + ` title="${escapeHtml(t("chat.att_zoom"))}">`
        + `<img src="${escapeHtml(_tUrl)}" alt=""></a>`
      : `<div class="chip-ico">${a.uploading ? ic("loader", { cls: "ic-spin" }) : ic(_ico)}</div>`;
    let meta;
    if (a.uploading) meta = a.statusText || "đang xử lý...";
    else if (a.statusText) meta = a.statusText;
    else if (a.kind === "folder") {
      const n = (a.files && a.files.length) || a.fileCount || 0;
      let chipTxt = _chuFile("app.folder_chip", "thư mục · {n} file");
      meta = chipTxt.replace("{n}", String(n)) + (a.size ? (" · " + fmtSize(a.size)) : "");
    } else meta = fmtSize(a.size) + (a.folder ? ` → ${escapeHtml(a.folder)}` : "");
    const _nutTaiLai = (a.loi && a.file && !a.uploading)
      ? `<button class="chip-retry" data-i="${i}" title="Tải lại" aria-label="Tải lại">${ic("rotate-cw")}</button>`
      : "";
    chip.innerHTML = `${thumb}<div class="chip-info"><span class="chip-name">${escapeHtml(a.name)}</span><span class="chip-meta">${meta}</span></div>${_nutTaiLai}<button class="chip-x" data-i="${i}">${ic("x")}</button>`;
    attachBar.appendChild(chip);
  });
  if (attachNote) {
    const note = document.createElement("div");
    note.className = "attach-note";
    note.textContent = attachNote;
    attachBar.appendChild(note);
  }
  attachBar.querySelectorAll(".chip-retry").forEach(b =>
    b.addEventListener("click", () => taiLaiDinhKem(+b.dataset.i)));
  attachBar.querySelectorAll(".chip-x").forEach(b =>
    b.addEventListener("click", () => {
      if (b.dataset.unpin) JavisPin.clear();
      else removeAttachment(+b.dataset.i);
    }));
}

// Bấm chip ghim = quay lại chỉnh sửa chính file đó. Ba đường, thử theo thứ tự:
//   1. Trình sửa ĐÍNH của console.js (JavisOpenNoteAt) - cùng cái mở ra lúc đầu, có cây vault
//      bên cạnh; nó tự biết file đang mở sẵn thì chỉ đưa mắt về chứ không nạp lại (giữ chữ
//      đang gõ dở). Trả false khi màn hẹp hoặc chưa nạp xong console.js.
//   2. Khung sửa bung giữa màn (file-editor.js) - đường lui cho điện thoại.
//   3. Trang Tệp tin - cùng đường mà link file trong chat vẫn đi.
// pinnedNote.rel là path theo TRẦN DUYỆT (openNote ghim lại đúng cái nó nhận); cả (2) và (3)
// đều nhận path trần lẫn path gốc brain nên không phải gọt gì thêm.
function reopenPinnedNote() {
  if (!pinnedNote || !pinnedNote.rel) return;
  const rel = pinnedNote.rel;
  try {
    if (typeof window.JavisOpenNoteAt === "function" && window.JavisOpenNoteAt(rel, pinnedNote.name)) return;
  } catch (e) {}
  if (typeof window.JavisEditFile === "function") { window.JavisEditFile(rel); return; }
  if (typeof window.JavisOpenFiles === "function") window.JavisOpenFiles(rel);
}

// API cho console.js (trình sửa note) gọi khi mở/đóng file.
const JavisPin = {
  get() { return pinnedNote; },
  set(note) {
    if (!note || !note.abs) return;
    pinnedNote = { name: note.name || note.rel || "", rel: note.rel || "",
                   abs: note.abs, brain: currentBrainPath(),
                   sessionId: savedSessionId || null };
    _pinSave(); renderChips();
  },
  clear() { pinnedNote = null; _pinSave(); renderChips(); },
};
window.JavisPin = JavisPin;
function fmtSize(b) {
  if (b < 1024) return b + " B";
  if (b < 1048576) return (b / 1024).toFixed(0) + " KB";
  return (b / 1048576).toFixed(1) + " MB";
}
function removeAttachment(i) {
  const a = pendingAttachments[i];
  if (a && a.preview) URL.revokeObjectURL(a.preview);
  pendingAttachments.splice(i, 1);
  attachNote = "";
  renderChips();
}
function clearAttachments() {
  pendingAttachments.forEach(a => { if (a.preview) URL.revokeObjectURL(a.preview); });
  pendingAttachments = [];
  attachNote = "";
  renderChips();
}

const CHAT_DOC_MAX = 3;
const CHAT_IMG_MAX = 4;
const CHAT_DOC_BYTES = 15 * 1024 * 1024;
const CHAT_IMG_BYTES = 8 * 1024 * 1024;
const CHAT_IMG_EXT = /\.(png|jpe?g|gif|webp|bmp)$/i;

function fileLaAnh(file) {
  const mime = String(file.type || "");
  if (mime.startsWith("image/")) return true;
  return CHAT_IMG_EXT.test(file.name || "");
}
function _chuFile(key, macDinh) {
  try { if (typeof t === "function") return t(key); } catch (e) {}
  return macDinh;
}
function chanFileChat(file, dangThem) {
  const anh = fileLaAnh(file);
  const da = pendingAttachments.filter(a => (a.kind === "image") === anh).length
    + dangThem.filter(f => fileLaAnh(f) === anh).length;
  if (anh) {
    if (da >= CHAT_IMG_MAX) return _chuFile("bar.file_img_count", "Đã đủ 4 ảnh mỗi lượt.");
    if (file.size > CHAT_IMG_BYTES) return _chuFile("bar.file_img_size", "Ảnh này nặng hơn 8 MB.");
  } else {
    if (da >= CHAT_DOC_MAX) return _chuFile("bar.file_doc_count", "Đã đủ 3 file tài liệu mỗi lượt.");
    if (file.size > CHAT_DOC_BYTES) return _chuFile("bar.file_doc_size", "File này nặng hơn 15 MB.");
  }
  return "";
}
function nhanFileChat(files) {
  const nhan = [];
  let loi = "";
  for (const f of files || []) {
    if (!f) continue;
    const mot = chanFileChat(f, nhan);
    if (mot) loi = mot;
    else nhan.push(f);
  }
  if (loi) attachNote = loi;
  else if (nhan.length) attachNote = "";
  nhan.forEach(f => uploadFile(f));
  renderChips();
}

// Tải file lên khung chat (backport từ gốc 0.64.43/0.64.51):
// chip hiện % đã gửi, canh kẹt thay trần 3 phút, tự thử lại khi mạng đứng, nút tải lại.
const TAI_KET_MS = 30000;
const TAI_CHO_MAY_CHU_MS = 90000;
const TAI_THU_LAI = 2;

function guiUpload(fd, onTien, opt) {
  opt = opt || {};
  const XHR = opt.XHR || XMLHttpRequest;
  // PHẢI bọc bằng hàm mũi tên (gốc 0.64.51). `{ setInterval, clearInterval }` rồi gọi
  // dongHo.setInterval(...) → trình duyệt ném "Illegal invocation", mọi file báo "lỗi mạng".
  const dongHo = opt.dongHo || {
    now: () => Date.now(),
    setInterval: (fn, ms) => setInterval(fn, ms),
    clearInterval: (id) => clearInterval(id),
  };
  const ketMs = opt.ketMs || TAI_KET_MS, choMs = opt.choMs || TAI_CHO_MAY_CHU_MS;
  return new Promise((resolve, reject) => {
    const xhr = new XHR();
    let moc = dongHo.now(), guiXong = false, xong = false, ly = null;
    const ket = (loai) => { if (xong) return; ly = loai; try { xhr.abort(); } catch (e) {} };
    const canh = dongHo.setInterval(() => {
      const im = dongHo.now() - moc;
      if (!guiXong && im > ketMs) ket("stall");
      else if (guiXong && im > choMs) ket("server");
    }, 2000);
    const het = (fn, v) => { if (xong) return; xong = true; dongHo.clearInterval(canh); fn(v); };
    const loi = (loai) => { const e = new Error(loai); e.kind = loai; return e; };
    xhr.upload.onprogress = (e) => {
      moc = dongHo.now();
      if (onTien && e.lengthComputable) onTien(e.loaded, e.total);
    };
    xhr.upload.onload = () => { guiXong = true; moc = dongHo.now(); if (onTien) onTien(-1, -1); };
    xhr.onload = () => het(resolve, { status: xhr.status, text: xhr.responseText });
    xhr.onerror = () => het(reject, loi("net"));
    xhr.onabort = () => het(reject, loi(ly || "net"));
    try {
      xhr.open("POST", "/upload");
      xhr.send(fd);
    } catch (e) {
      het(reject, Object.assign(loi("client"), { chiTiet: (e && e.message) || String(e) }));
    }
  });
}

async function uploadFile(file, att) {
  const isImg = (typeof fileLaAnh === "function") ? fileLaAnh(file) : file.type.startsWith("image/");  let _xong = null;
  const moi = !att;
  if (moi) {
    att = {
      name: file.name || "paste.png",
      kind: isImg ? "image" : "file",
      preview: isImg ? URL.createObjectURL(file) : null,
      path: null, size: file.size, sources: null, attachments: null,
    };
  }
  att.file = file;
  att.uploading = true; att.loi = false; att.statusText = "đang tải...";
  att.xong = new Promise(r => { _xong = r; });
  if (moi) pendingAttachments.push(att);  renderChips();
  try {
    await _taiLen(file, att);
  } finally {
    att.uploading = false;
    renderChips();
    if (_xong) _xong();
  }
}
function _mb(b) { return (b / 1048576).toFixed(1).replace(/\.0$/, ""); }
async function _taiLen(file, att) {
  let ve = 0;
  const onTien = (daGui, tong) => {
    if (daGui < 0) att.statusText = "máy chủ đang lưu";
    else {
      const pct = tong ? Math.min(99, Math.floor(daGui * 100 / tong)) : 0;
      att.statusText = tong >= 1048576
        ? ("đang gửi " + pct + "% · " + _mb(daGui) + "/" + _mb(tong) + " MB")
        : ("đang gửi " + pct + "%");
    }
    const bay = Date.now();
    if (daGui < 0 || bay - ve > 250) { ve = bay; renderChips(); }
  };
  for (let lan = 0; ; lan++) {
    const fd = new FormData();
    fd.append("file", file, att.name);
    fd.append("brain", currentBrainPath());
    let resp;
    try {
      resp = await guiUpload(fd, onTien);
    } catch (e) {
      const kind = (e && e.kind) || (e && e.name === "TypeError" ? "client" : "net");
      if (kind === "client") {
        try { console.error("[upload] lỗi phía trình duyệt:", e); } catch (_e) {}
        att.loi = true;
        att.statusText = "lỗi trình duyệt: " + String((e && (e.chiTiet || e.message)) || e).slice(0, 80);
        renderChips();
        return;
      }
      if (kind !== "server" && lan < TAI_THU_LAI) {
        att.statusText = "thử lại lần " + (lan + 2) + "...";
        renderChips();
        await new Promise(r => setTimeout(r, 1500 * (lan + 1)));
        continue;
      }
      att.loi = true;
      att.statusText = kind === "stall" ? "mạng đứng - bấm tải lại"
        : kind === "server" ? "máy chủ im - bấm tải lại"
        : "lỗi mạng - bấm tải lại";
      renderChips();
      return;
    }
    if (resp.status < 200 || resp.status >= 300) {
      att.loi = true;
      att.statusText = "lỗi máy chủ (" + resp.status + ")";
      renderChips();
      return;
    }
    let up;
    try { up = JSON.parse(resp.text || "{}"); }
    catch (e) {
      att.loi = true;
      att.statusText = "lỗi phản hồi máy chủ";
      renderChips();
      return;
    }
    if (!up.ok) {
      att.loi = true;
      att.statusText = up.error ? ("lỗi: " + up.error) : "lỗi upload";
      renderChips();
      return;
    }
    att.path = up.staged; att.name = up.name; att.size = up.size; att.kind = up.kind;
    att.url = up.url || "";
    att.sources = up.sources; att.attachments = up.attachments;
    att.loi = false; att.statusText = "";
    renderChips();
    return;
  }
}
function taiLaiDinhKem(i) {
  const a = pendingAttachments[i];
  if (!a || !a.file || a.uploading) return;
  uploadFile(a.file, a);
}

document.getElementById("attachBtn").addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", () => {
  nhanFileChat(fileInput.files);  fileInput.value = "";
});

// ---- Chọn THƯ MỤC trên máy (cạnh nút đính kèm) ----
const FOLDER_MAX_FILES = 50;
const FOLDER_MAX_TOTAL = 100 * 1024 * 1024;
const folderInput = document.getElementById("folderInput");
const folderBtn = document.getElementById("folderBtn");

async function _walkDirHandle(dirHandle, prefix, out) {
  for await (const [name, handle] of dirHandle.entries()) {
    const rel = prefix ? (prefix + "/" + name) : name;
    if (handle.kind === "file") {
      const file = await handle.getFile();
      out.push({ file, rel });
    } else if (handle.kind === "directory") {
      await _walkDirHandle(handle, rel, out);
    }
  }
}

function _filesFromFolderInput(fileList) {
  const out = [];
  for (const f of fileList || []) {
    const rel = (f.webkitRelativePath || f.name || "").replace(/\\/g, "/");
    if (!rel) continue;
    out.push({ file: f, rel });
  }
  return out;
}

async function chonFolderChat() {
  let items = [];
  let folderName = "folder";
  try {
    if (window.showDirectoryPicker) {
      const handle = await window.showDirectoryPicker({ mode: "read" });
      folderName = handle.name || folderName;
      await _walkDirHandle(handle, "", items);
      items = items.map(it => ({ file: it.file, rel: folderName + "/" + it.rel }));
    } else if (folderInput) {
      folderInput.value = "";
      folderInput.click();
      return;
    } else {
      attachNote = _chuFile("bar.folder_unsupported", "Trình duyệt không hỗ trợ chọn thư mục.");
      renderChips();
      return;
    }
  } catch (e) {
    if (e && e.name === "AbortError") return;
    if (folderInput) { folderInput.value = ""; folderInput.click(); return; }
    attachNote = (e && e.message) || _chuFile("bar.folder_unsupported", "Trình duyệt không hỗ trợ chọn thư mục.");
    renderChips();
    return;
  }
  await taiFolderChat(items, folderName);
}

async function taiFolderChat(items, folderName) {
  if (!items || !items.length) {
    attachNote = _chuFile("bar.folder_empty", "Thư mục trống hoặc không đọc được file nào.");
    renderChips();
    return;
  }
  if (items.length > FOLDER_MAX_FILES) {
    attachNote = _chuFile("bar.folder_too_many", "Thư mục quá nhiều file (tối đa 50).");
    renderChips();
    return;
  }
  let total = 0;
  const accepted = [];
  const skipNotes = [];
  for (const it of items) {
    const f = it.file;
    const rel = it.rel;
    if (!f) continue;
    const anh = fileLaAnh(f);
    if (anh && f.size > CHAT_IMG_BYTES) { skipNotes.push(rel + ": ảnh > 8MB"); continue; }
    if (!anh && f.size > CHAT_DOC_BYTES) { skipNotes.push(rel + ": file > 15MB"); continue; }
    total += f.size;
    if (total > FOLDER_MAX_TOTAL) {
      attachNote = "Thư mục vượt tổng 100 MB.";
      renderChips();
      return;
    }
    accepted.push(it);
  }
  if (!accepted.length) {
    attachNote = skipNotes.slice(0, 3).join("; ") || _chuFile("bar.folder_empty", "Thư mục trống hoặc không đọc được file nào.");
    renderChips();
    return;
  }
  let _xong = null;
  const att = {
    name: folderName || "folder",
    kind: "folder",
    uploading: true,
    statusText: "đang tải thư mục...",
    path: null,
    size: total,
    files: [],
    fileCount: accepted.length,
    sources: null,
    attachments: null,
    preview: null,
  };
  att.xong = new Promise(r => { _xong = r; });
  pendingAttachments.push(att);
  attachNote = skipNotes.length ? ("Bỏ qua " + skipNotes.length + " file quá nặng") : "";
  renderChips();
  try {
    const fd = new FormData();
    for (const it of accepted) {
      fd.append("files", it.file, it.file.name || "file");
      fd.append("relpaths", it.rel);
    }
    fd.append("brain", currentBrainPath());
    fd.append("folder_name", folderName || "folder");
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 300000);
    let resp;
    try {
      resp = await fetch("/upload/folder", { method: "POST", body: fd, signal: ctrl.signal });
    } finally {
      clearTimeout(timer);
    }
    if (!resp.ok) {
      att.uploading = false;
      att.statusText = "lỗi máy chủ (" + resp.status + ")";
      renderChips();
      return;
    }
    const up = await resp.json();
    if (!up.ok) {
      att.uploading = false;
      att.statusText = up.error ? ("lỗi: " + up.error) : "lỗi upload thư mục";
      renderChips();
      return;
    }
    att.path = up.root;
    att.name = up.name || folderName;
    att.size = up.size || total;
    att.files = up.files || [];
    att.fileCount = att.files.length;
    att.sources = up.sources;
    att.attachments = up.attachments;
    att.uploading = false;
    att.statusText = "";
    if (up.skipped && up.skipped.length) {
      attachNote = "Bỏ qua " + up.skipped.length + " file trên máy chủ";
    }
  } catch (e) {
    att.uploading = false;
    att.statusText = (e && e.name === "AbortError") ? "quá thời gian tải" : "lỗi mạng";
  } finally {
    renderChips();
    if (_xong) _xong();
  }
}

if (folderBtn) folderBtn.addEventListener("click", () => { chonFolderChat(); });
if (folderInput) {
  folderInput.addEventListener("change", () => {
    const items = _filesFromFolderInput(folderInput.files);
    let folderName = "folder";
    if (items[0] && items[0].rel.includes("/")) folderName = items[0].rel.split("/")[0];
    taiFolderChat(items, folderName);
    folderInput.value = "";
  });
}

// Dán ảnh (Ctrl+V) + dán VĂN BẢN SIÊU DÀI thành file .txt đính kèm (kiểu Claude):
// bài dài nhồi thẳng vào ô chat vừa khó đọc vừa nặng khung hội thoại - biến thành
// file thì VMOS đọc trọn vẹn còn màn hình chỉ hiện một chip gọn.
const PASTE_TXT_CHARS = 1500;   // vượt MỘT trong hai ngưỡng là thành file
const PASTE_TXT_LINES = 25;
function pasteAsTxt(text) {
  const d = new Date(), p = n => String(n).padStart(2, "0");
  const name = `van-ban-dan-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}.txt`;
  const f = new File([new Blob([text], { type: "text/plain" })], name, { type: "text/plain" });
  nhanFileChat([f]);
}
document.addEventListener("paste", (e) => {
  const items = e.clipboardData?.items;
  if (!items) return;
  for (const it of items) {
    if (it.kind === "file") {
      const f = it.getAsFile();
      if (f) { nhanFileChat([f]); e.preventDefault(); }
    }
  }
  // Văn bản dài: CHỈ khi đang dán vào ô chat - không cướp paste của các ô khác
  // (form Kết nối, đặt tên brain...). Ô chat ngắn vẫn dán chữ bình thường.
  if (e.defaultPrevented || e.target !== chatInput) return;
  const txt = e.clipboardData.getData("text/plain") || "";
  if (txt.length > PASTE_TXT_CHARS || txt.split("\n").length > PASTE_TXT_LINES) {
    e.preventDefault();
    pasteAsTxt(txt);
  }
});

// Kéo-thả file
// Vài khung có ô thả RIÊNG của nó (ngăn kéo project...) và tự đánh dấu [data-localdrop].
// Thả vào đó thì file phải đi vào đúng khung đó, không được rơi tiếp xuống khung chat -
// chủ repo báo 03/09: kéo file vào ô "kéo thả vào đây" của project thì nó nhảy sang chat.
const inLocalDrop = (e) => !!(e.target && e.target.closest && e.target.closest("[data-localdrop]"));
let dragDepth = 0;
window.addEventListener("dragenter", (e) => {
  if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) {
    dragDepth++; if (!inLocalDrop(e)) dropOverlay.classList.add("show");
  }
});
// dragover nổ liên tục nên nó là chỗ chuẩn nhất để bật/tắt lớp phủ: rê qua ô thả riêng thì
// lớp phủ biến đi, rê ra ngoài lại hiện.
window.addEventListener("dragover", (e) => {
  e.preventDefault();
  if (inLocalDrop(e)) dropOverlay.classList.remove("show");
  else if (dragDepth > 0) dropOverlay.classList.add("show");
});
window.addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; dropOverlay.classList.remove("show"); } });
window.addEventListener("drop", (e) => {
  dragDepth = 0; dropOverlay.classList.remove("show");
  if (inLocalDrop(e)) return;   // chỗ kia đã preventDefault + chặn bọt, không đụng vào
  e.preventDefault();
  if (e.dataTransfer?.files) nhanFileChat(e.dataTransfer.files);});

// ============================================
// Events
// ============================================
chatInput.addEventListener("input", () => {
  chatInput.style.height = "auto";
  // Ô nhập NỞ THEO CHỮ như claude.ai (chủ yêu cầu 27/08): xuống dòng là thấy toàn bộ văn
  // bản, không phải cuộn trong một ô 3 dòng. Trần ở trang Trò chuyện là 40% màn hình
  // (đo lúc gõ nên đổi cỡ cửa sổ vẫn đúng); màn chính ô nhập nằm trong cột phải hẹp hơn
  // nên trần 200px, quá nữa mới cuộn trong ô. CSS chỉ giữ lưới đỡ 45vh, không chặn nữa.
  const _cap = document.body.classList.contains("on-chat")
    ? Math.round(window.innerHeight * 0.4) : 200;
  chatInput.style.height = Math.min(chatInput.scrollHeight, _cap) + "px";
});
// Bộ gõ tiếng Việt/IME có thể phát keydown Enter trước compositionend. Nếu gửi và xoá
// textarea ở thời điểm đó, trình duyệt sẽ chốt phần chữ đang ghép vào ô vừa xoá, làm sót
// lại ký tự hoặc từ cuối. Giữ cờ riêng cho các trình duyệt báo isComposing không ổn định.
let chatInputComposing = false;
chatInput.addEventListener("compositionstart", () => { chatInputComposing = true; });
chatInput.addEventListener("compositionend", () => { chatInputComposing = false; });
chatInput.addEventListener("keydown", (e) => {
  if (chatInputComposing || e.isComposing || e.keyCode === 229) return;
  // Máy chạm (điện thoại/tablet): Enter là XUỐNG DÒNG như mọi app nhắn tin, gửi bằng nút
  // Gửi. Bàn phím ảo không có Shift+Enter nên giữ lối desktop là user không cách nào viết
  // tin nhiều dòng. Đo bằng pointer: coarse (con trỏ CHÍNH là ngón tay) chứ không đo bề
  // rộng màn hình - laptop cảm ứng có chuột vẫn giữ Enter-gửi như cũ.
  if (window.matchMedia("(pointer: coarse)").matches) return;
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(); }
});
sendBtn.addEventListener("click", () => sendMessage());

// Chế độ luôn nghe (hands-free): bấm 1 lần → nghe liên tục đến khi bấm lại
let handsFree = false;

// Tắt rảnh tay từ chỗ KHÔNG phải cú bấm của người dùng (mic hỏng). Gom về một hàm vì trạng
// thái này nằm ở ba nơi - biến, lớp CSS của nút, và công tắc loa - và bỏ sót một nơi thì giao
// diện nói dối: nút vẫn sáng "đang nghe" trong khi không có gì đang nghe cả.
function tatRanhTay() {
  if (!handsFree) return;
  handsFree = false;
  voiceBtn.classList.remove("handsfree");
  try { if (window.JavisTts) window.JavisTts.set(false); } catch (e) {}
}

// Cuộc họp cần mic riêng (Moonshine/Web Speech). Rảnh tay nếu còn bật sẽ cướp mic lại sau 500ms.
window.javisReleaseMicForMeeting = function () {
  try { tatRanhTay(); } catch (e) {}
  try { if (voice && voice.stopListening) voice.stopListening(); } catch (e) {}
  try { if (voice && voice._stopMicMeter) voice._stopMicMeter(); } catch (e) {}
};

// Câu báo lỗi mic. Nói ĐÚNG nguyên nhân, vì ba nguyên nhân cần ba hành động khác hẳn nhau và
// câu chung "hãy cấp quyền" là lời khuyên KHÔNG LÀM ĐƯỢC với hai trong ba trường hợp.
function alertMic(err) {
  if (err === "not-allowed") {
    // Trang không chạy ở ngữ cảnh bảo mật thì trình duyệt chặn thẳng, và KHÔNG hề hỏi quyền.
    // Bảo họ "cấp quyền" lúc này là chỉ họ đi tìm một cái nút không tồn tại. Hay gặp khi mở
    // VMOS qua địa chỉ LAN hoặc tên miền chưa có HTTPS.
    if (!window.isSecureContext) {
      alert("Trình duyệt chặn micro vì trang này không chạy qua kết nối bảo mật." + "\n" + "\n"
        + "Mở VMOS bằng http://localhost:7777 trên chính máy chạy VMOS, hoặc cho tên miền của bạn dùng HTTPS.");
    } else {
      alert("Bạn cần cấp quyền microphone cho trang này." + "\n" + "\n"
        + "Bấm biểu tượng ổ khoá cạnh thanh địa chỉ để cấp lại, rồi bấm nút mic lần nữa.");
    }
  } else if (err === "audio-capture") {
    // Trước đây lỗi này im lặng hoàn toàn: mic không bao giờ chạy mà không ai nói vì sao.
    alert("Không tìm thấy microphone nào trên máy này." + "\n" + "\n"
      + "Nếu bạn đang điều khiển máy từ xa thì mic của máy bạn ngồi thường không đi theo.");
  } else if (err === "service-not-allowed") {
    alert("Trình duyệt đang chặn dịch vụ nhận giọng nói." + "\n" + "\n"
      + "Kiểm tra cài đặt quyền riêng tư của trình duyệt, hoặc thử Chrome/Edge.");
  } else if (err === "not-supported") {
    alert("Trình duyệt không hỗ trợ nhận giọng. Dùng Chrome/Edge.");
  }
  // Lỗi khác (mạng, start-failed…) KHÔNG hiện hộp thoại: chúng thoáng qua và tự thử lại được,
  // còn hộp thoại thì chặn cứng cả trang.
}
voiceBtn.addEventListener("click", () => {
  if (!voice.isSupported()) { alert("Trình duyệt không hỗ trợ giọng nói. Mở Google Chrome hoặc Edge tại http://127.0.0.1:7777 — đừng dùng cửa sổ xem trong Cursor."); return; }
  handsFree = !handsFree;
  voiceBtn.classList.toggle("handsfree", handsFree);
  // Loa đi theo mic (chủ repo yêu cầu 02/09): bật nghe là muốn NÓI CHUYỆN bằng giọng, nên
  // VMOS phải đáp bằng giọng; tắt nghe là quay về gõ chữ, VMOS im. Điện thoại từng không
  // có chỗ nào bật loa cả, nên gộp vào mic là một nút lo cả hai chiều.
  try { if (window.JavisTts) window.JavisTts.set(handsFree); } catch (e) {}
  if (handsFree) {
    setOrbState("listening", "ĐANG NGHE • LUÔN");
    voiceInterim.textContent = "Hãy nói…";
    voice.startListening();
  } else {
    voice.stopListening();
    voiceInterim.textContent = "";
    setOrbState("", "SẴN SÀNG");
  }
});

setInterval(() => {
  // `micHong()` là chốt thứ hai (chốt thứ nhất là tatRanhTay() trong onError). Giữ cả hai vì
  // vòng này chạy hai lần mỗi giây: sót một nhịp là một hộp thoại nữa đập vào mặt người dùng.
  // Đang ghi cuộc họp → đừng cướp mic (hôm nay họp "không nghe được" vì vòng này).
  if (window.JavisMeetings && window.JavisMeetings.isRecording && window.JavisMeetings.isRecording()) {
    return;
  }
  if (handsFree && !voice.isListening && !isProcessing && !voice.isSpeaking()
      && !(voice.micHong && voice.micHong())) {
    voice.startListening(true);   // true = máy tự gọi, không phải người bấm
  }
}, 500);

let spacePressed = false;
document.addEventListener("keydown", (e) => {
  // KHÔNG cướp phím Space khi con trỏ đang ở BẤT KỲ ô nhập nào (input/textarea/select/
  // contenteditable) - nếu không sẽ không gõ được dấu cách trong form skill, editor file, settings…
  const _ae = document.activeElement;
  const _typing = _ae && (_ae.tagName === "INPUT" || _ae.tagName === "TEXTAREA" || _ae.tagName === "SELECT" || _ae.isContentEditable);
  if (e.code === "Space" && !handsFree && !spacePressed && !_typing) {
    // Bấm-giữ Space cũng là mở mic -> bật loa. Thả phím là hết câu, không phải "tắt nghe",
    // nên KHÔNG tắt loa ở keyup - tắt thì câu trả lời ngay sau đó bị câm.
    try { if (window.JavisTts) window.JavisTts.set(true); } catch (e2) {}
    e.preventDefault(); spacePressed = true; voice.startListening();
  }
  if (e.code === "Escape") {
    // Esc chỉ thoát chế độ rảnh tay + tắt mic + đóng popup node nếu đang mở. KHÔNG còn dừng câu
    // trả lời hay ngắt VMOS đang nói (đã bỏ theo yêu cầu - đã có nút bật/tắt tiếng và nút Dừng).
    handsFree = false; voiceBtn.classList.remove("handsfree");
    voice.stopListening();
    try { if (window.JavisTts) window.JavisTts.set(false); } catch (e2) {}   // Esc = thoát nói chuyện bằng giọng
    if (typeof closeNodePopup === "function") closeNodePopup();
  }
});
document.addEventListener("keyup", (e) => {
  if (e.code === "Space" && spacePressed) { spacePressed = false; voice.stopListening(); }
});

// Reset
document.getElementById("resetBtn").addEventListener("click", () => {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ action: "reset" }));
  chatArea.innerHTML = "";
  convo = []; savedSessionId = null;   // xoá phiên đã lưu (số liệu giữ nguyên)
  persistSession();
});
var chatNewBtn = document.getElementById("chatNewBtn");
if (chatNewBtn) chatNewBtn.addEventListener("click", () => { newChat(); });

// Voice picker
const voicePickerBtn = document.getElementById("voicePickerBtn");
const voicePopover = document.getElementById("voicePopover");
const rateSlider = document.getElementById("rateSlider");
const rateLabel = document.getElementById("rateLabel");
const savedVoice = localStorage.getItem("javis.voice") || "vi-VN-HoaiMyNeural";
const _rawRate = localStorage.getItem("javis.rate");
let savedRate = parseFloat(_rawRate || "1.25");
if (!_rawRate || _rawRate === "1.10" || _rawRate === "1.1") savedRate = 1.25;
document.querySelector(`input[name="voice"][value="${savedVoice}"]`)?.click();
rateSlider.value = savedRate; rateLabel.textContent = savedRate.toFixed(2) + "×";
voice.setVoice(savedVoice); voice.setRate(rateToPct(savedRate));
function rateToPct(r) { const p = ((r - 1) * 100).toFixed(0); return (p >= 0 ? "+" : "") + p + "%"; }
voicePickerBtn.addEventListener("click", (e) => { e.stopPropagation(); voicePopover.classList.toggle("open"); });
document.addEventListener("click", (e) => { if (!voicePopover.contains(e.target) && e.target !== voicePickerBtn) voicePopover.classList.remove("open"); });
document.querySelectorAll('input[name="voice"]').forEach(r => r.addEventListener("change", () => { voice.setVoice(r.value); localStorage.setItem("javis.voice", r.value); }));
const savedRecLang = localStorage.getItem("javis.recLang") || "vi-VN";
const recLangInput = document.querySelector(`input[name="recognitionLang"][value="${savedRecLang}"]`);
if (recLangInput) recLangInput.checked = true;
voice.setRecognitionLang(savedRecLang);
document.querySelectorAll('input[name="recognitionLang"]').forEach(r => r.addEventListener("change", () => { voice.setRecognitionLang(r.value); localStorage.setItem("javis.recLang", r.value); }));
const qsEar = document.getElementById("qsEar");
if (qsEar) qsEar.addEventListener("change", async () => {
  const fd = new FormData();
  fd.append("section", "voice");
  fd.append("data", JSON.stringify({ ear: qsEar.value }));
  try { await fetch("/settings", { method: "POST", body: fd }); } catch (e) {}
  napTaiNghe();
});

async function refreshSttHint() {
  await voice.refreshSttStatus();
  const el = document.getElementById("sttEngineHint");
  if (!el) return;
  el.textContent = voice._useWhisper()
    ? ("Nhận dạng: Whisper · " + (voice._sttModel || "large-v3") + " (chuẩn tiếng Việt)")
    : "Nhận dạng: Web Speech (dự phòng). Dán Groq API key ở Models để nghe chuẩn hơn.";
}
refreshSttHint();
// Sau khi lưu Models/key, mở lại popover giọng cũng cập nhật.
document.getElementById("voicePickerBtn")?.addEventListener("click", () => { refreshSttHint(); });
rateSlider.addEventListener("input", () => { const r = parseFloat(rateSlider.value); rateLabel.textContent = r.toFixed(2) + "×"; voice.setRate(rateToPct(r)); localStorage.setItem("javis.rate", r.toString()); });
document.getElementById("testVoiceBtn").addEventListener("click", () => {
  const v = document.querySelector('input[name="voice"]:checked').value;
  // force: nghe thử là hành động chủ động của user, phải kêu kể cả khi đang tắt tiếng (mặc định).
  voice.speak(v.includes("HoaiMy") ? "Xin chào, em là HoaiMy, trợ lý của bạn." : "Xin chào, tôi là NamMinh, trợ lý của bạn.", { force: true });
});
// Nút loa header (#ttsToggle) và thanh nhập (#ttsToggleBar) đã bỏ - công tắc giọng
// chỉ còn ở Cài đặt nhanh (quick-settings.js) + bật theo mic (JavisTts.set).

// Resume AudioContext khi user tương tác lần đầu (để analyser pulse hoạt động)
function resumeAudio() {
  try { voice._ensureCtx(); } catch (e) {}
}
document.addEventListener("click", resumeAudio, { once: true });
document.addEventListener("keydown", resumeAudio, { once: true });


// Nhãn hiển thị cho TỪNG provider. Trước đây chỉ có hai nhánh openrouter-hoặc-CLI, nên chọn
// Groq/Gemini/OpenAI đều bị dán nhãn "CLI" - vừa sai, vừa phạm đúng luật trong CLAUDE.md là
// phải trả lời ĐÚNG engine đang chạy.
const ENGINE_LABEL = {
  "anthropic-cli": "Claude Code", "openai-oauth": "ChatGPT", "openrouter": "OpenRouter",
  "openai": "OpenAI", "anthropic-api": "Anthropic", "gemini": "Gemini", "groq": "Groq",
  "ollama": "Ollama",
  // Hai engine CLI gói thuê bao. Nhãn phải TÁCH khỏi nhà cung cấp API cùng tên: khác đường
  // và khác hoá đơn (gói đã trả, so với API key trả theo lượt gọi).
  "grok-cli": "Grok Build", "antigravity-cli": "Antigravity",
};
// Một dòng nhỏ dưới câu trả lời: lượt này chạy BẰNG GÌ, ở chế độ nào, và tốn bao nhiêu
// token vào. Trước đây chuyện này hoàn toàn vô hình - chỉ lộ ra khi nhà cung cấp báo vượt hạn
// mức, tức là đã muộn. Thấy được thì người dùng tự biết mức vừa bật có ăn thật hay không.
// Tên NÓI ĐÚNG NÓ LÀM GÌ, không phải nó cũ hay mới. "Đường cũ" là góc nhìn của người viết
// code; với người dùng đó là chế độ gửi đủ mọi thứ, an toàn nhất, và đúng là thứ họ chọn khi
// bấm "Tắt" - gọi nó là "cũ" vừa nghe như đang xin lỗi, vừa làm người ta tưởng máy đang hỏng.
// Tên ở đây khớp tên nút bên trang Mức dùng để nhìn một dòng là biết mình đang ở đâu.
//
// Engine+model đứng ĐẦU dòng này từ 0.52.13. Trước đó nó là một badge riêng ở đầu khung hội
// thoại, và badge ấy có hai vấn đề: nó chiếm chỗ để lặp lại thứ thanh model ngay dưới ô chat
// đã nói, và nó chỉ nói về LƯỢT CUỐI - cuộn ngược lên một hội thoại từng đổi model, hay từng
// bị đẩy sang model dự phòng lúc model chính quá tải, thì badge nói sai về mọi tin phía trên.
// Gắn vào TỪNG TIN thì mỗi tin tự khai đúng bộ não đã sinh ra nó, và đầu khung được trả lại.
const CTX_PATH_LABEL = {
  legacy: "Đầy đủ", sources: "Tối ưu", fast: "Tức thì",
  readonly: "Tra cứu", orchestrator: "Tra cứu sâu", write: "Thực thi",
  workflow: "Quy trình",
  // Bot chuyên trách vốn nhẹ hơn cả mức Siêu tiết kiệm (không CLAUDE.md, không MEMORY.md,
  // không đặc tả tool) nên nó có tên riêng - gộp vào "Đầy đủ" là nói ngược hẳn sự thật.
  bot: "Bot chuyên trách",
};
function _renderCtxLine(msgEl, data) {
  // Có engine mà chưa có ctx_path thì VẪN vẽ: hai thứ đến từ hai chỗ khác nhau trong payload,
  // và bỏ cả dòng chỉ vì thiếu một nửa là mất luôn nửa đang có.
  if (!msgEl || !data || !(data.ctx_path || data.engine)) return;
  const cu = data.ctx_path === "legacy";
  const tok = Number(data.ctx_in) || 0;
  const old = msgEl.querySelector(".msg-ctx");
  if (old) old.remove();
  const el = document.createElement("div");
  // Lớp "saved" (tô khác) chỉ có nghĩa khi BIẾT lượt này đi đường tiết kiệm. Không có ctx_path
  // thì đừng đoán - gắn bừa là nói dối bằng màu sắc.
  el.className = "msg-ctx" + (data.ctx_path && !cu ? " saved" : "");
  // Bấm vào là sang trang Mức dùng, nơi có khối chọn mức ngay đầu trang - thấy chế độ đang
  // chạy mà không biết chỉnh ở đâu thì thông tin đó cũng chỉ để bực mình.
  el.dataset.usageGoto = "usage";
  const phan = [];
  if (data.engine) {
    // Tên model cắt ngắn cho vừa dòng; tên đầy đủ nằm ở tooltip bên dưới.
    phan.push((ENGINE_LABEL[data.engine] || data.engine)
              + (data.model ? " · " + _shortModel(data.model) : ""));
  }
  if (data.ctx_path) phan.push(CTX_PATH_LABEL[data.ctx_path] || data.ctx_path);
  if (tok) phan.push(_fmtTok(tok) + " token");
  el.textContent = phan.join(" · ");
  const chuThich = [];
  if (data.engine) {
    chuThich.push("Bộ não THẬT đã chạy lượt này"
                  + (data.model ? ": " + data.model : "")
                  + " (máy chủ khai, không phải model tự nhận).");
  }
  if (data.ctx_path) {
    chuThich.push(cu ? "Đang gửi đủ mọi thứ. Bấm để chọn mức tiết kiệm."
                     : "Đang tiết kiệm token. Bấm để xem chi tiết.");
  }
  el.title = chuThich.join("\n");
  msgEl.appendChild(el);
}

async function refreshTgStatus() {
  const el = document.getElementById("setTgStatus");
  if (!el) return;
  try {
    const s = await (await fetch("/telegram/status")).json();
    if (!s.enabled) el.innerHTML = ic("circle", { cls: "ic-fill ic-dim" }) + " Tắt";
    else if (!s.token_set) el.innerHTML = ic("triangle-alert", { cls: "ic-warn" }) + " Đã bật nhưng chưa có token";
    else el.innerHTML = s.running ? ic("circle", { cls: "ic-fill ic-ok" }) + " Đang chạy" + (s.chat_id ? " · chỉ chat_id " + s.chat_id : " · MỌI người (nên đặt chat_id)") : ic("loader") + " Chưa chạy (lưu lại)";
    // Menu lệnh "/" đặt hụt: bot vẫn chạy nên mọi thứ ở trên vẫn xanh, chỉ là gõ "/" trong
    // Telegram không sổ ra danh sách lệnh. Không nói ra thì không ai đoán được vì sao.
    if (s.loi_menu_lenh) el.innerHTML += '<div class="set-note">' + ic("triangle-alert", { cls: "ic-warn" }) + " " + escapeHtml(s.loi_menu_lenh) + "</div>";
  } catch (e) { el.textContent = ""; }
}


// ============================================
// Mức dùng (token VMOS tự đo, đa nhà cung cấp) - panel sidebar
// ============================================
const _PROV_LABEL = { cli: "Claude Code", codex: "ChatGPT", openrouter: "OpenRouter", openai: "OpenAI", "anthropic-api": "Anthropic", gemini: "Gemini", groq: "Groq", deepseek: "DeepSeek", ollama: "Ollama" };
function _fmtTok(n) {
  n = +n || 0;
  if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1) + "M";
  if (n >= 1e3) return (n / 1e3).toFixed(n >= 1e4 ? 0 : 1) + "k";
  return "" + n;
}
function _shortModel(m) { return (m || "").split("/").pop().replace(/^(claude-|gpt-)/, "").slice(0, 22); }
async function refreshUsage() {
  const el = document.getElementById("usagePanel"); if (!el) return;
  let d; try { d = await (await fetch("/usage")).json(); } catch (e) { return; }
  // Hôm nay chưa có lượt nào → hiện TỔNG tích luỹ để không trống trơn.
  let src = d.today, scope = "hôm nay";
  if ((!src || !(src.items || []).length) && d.all_time && (d.all_time.items || []).length) { src = d.all_time; scope = "tổng"; }
  const items = (src && src.items) || [];
  const tot = (src && src.total) || { in: 0, out: 0, cost: 0 };
  const row = (nameHtml, tok, extra) => `<div style="display:flex;justify-content:space-between;gap:6px;font-size:11px;padding:1px 0;${extra || ""}"><span style="color:var(--text2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${nameHtml}</span><span style="color:#7aa2ff;white-space:nowrap;font-variant-numeric:tabular-nums">${tok}</span></div>`;
  let html;
  if (!items.length) {
    html = `<div class="mcp-item dim">Chưa có lượt nào hôm nay</div>`;
  } else {
    html = items.map(i => {
      const lbl = _PROV_LABEL[i.provider] || escapeHtml(i.provider);
      const cost = i.cost > 0 ? ` · $${i.cost.toFixed(i.cost < 0.01 ? 4 : 2)}` : "";
      const nm = `${escapeHtml(lbl)} <span class="dim">${escapeHtml(_shortModel(i.model))}</span>`;
      return row(nm, `${_fmtTok(i.in)}↑ ${_fmtTok(i.out)}↓${cost}`);
    }).join("");
    html += row(`<b>Tổng ${scope}</b>`, `<b>${_fmtTok(tot.in)}↑ ${_fmtTok(tot.out)}↓${tot.cost > 0 ? " · $" + tot.cost.toFixed(2) : ""}</b>`, "border-top:1px solid var(--hairline);margin-top:2px;padding-top:3px");
  }
  html += await _usageSavingRow();
  if (d.openrouter && d.openrouter.remaining != null) {
    html += row("OpenRouter còn", `$${(+d.openrouter.remaining).toFixed(2)}`, "margin-top:4px;color:var(--green)");
  }
  el.innerHTML = html;
}

// Một dòng "đang tiết kiệm bao nhiêu" ngay dưới bảng Mức dùng.
//
// Vì sao đặt ở đây: panel này trả lời "tiêu bao nhiêu", nhưng con số đó vô nghĩa nếu không
// biết mình đang ở mức nào. Người dùng nhìn thấy 40k token mà không biết đáng lẽ là 400k, hay
// đáng lẽ chỉ 4k. Ghép hai thứ lại thì một liếc mắt là đủ hiểu.
//
// Cache 60 giây: refreshUsage chạy sau MỖI lượt chat, mà /runtime/muc phải dựng lại prompt
// thật để ước lượng - gọi mỗi lượt là tự bắt mình trả giá cho cái panel đo giá.
let _savingCache = { at: 0, html: "" };
async function _usageSavingRow() {
  const now = Date.now();
  if (now - _savingCache.at < 60000) return _savingCache.html;
  let d;
  try { d = await (await fetch("/runtime/muc")).json(); }
  catch (e) { return _savingCache.html; }
  const ten = ((d.danh_sach || []).find(p => p.id === d.muc) || {}).nhan
    || (d.muc === "custom" ? "Tự chỉnh" : "?");
  const dod = d.do_duoc || {};
  const uoc = ((d.uoc_tinh || {}).muc || {})[d.muc] || {};
  // Ưu tiên số ĐO ĐƯỢC; chưa đủ dữ liệu thì mới dùng ước lượng, và nói rõ là ước lượng.
  let phu;
  if (dod.du_du_lieu) phu = `giảm ${dod.phan_tram}% (đo thật)`;
  else if (d.muc === "off") phu = "chưa bật tiết kiệm";
  else if (uoc.phan_tram) phu = `giảm ~${uoc.phan_tram}% (ước lượng)`;
  else phu = "chưa đo được";
  const html = `<div style="display:flex;justify-content:space-between;gap:6px;font-size:11px;padding:3px 0 0;margin-top:3px;border-top:1px solid var(--hairline);cursor:pointer" data-usage-goto="usage" title="Mở trang Mức dùng">`
    + `<span style="color:var(--text2)">Tiết kiệm: <b>${escapeHtml(ten)}</b></span>`
    + `<span style="color:#7aa2ff;white-space:nowrap">${escapeHtml(phu)}</span></div>`;
  _savingCache = { at: now, html };
  return html;
}

// Bấm vào dòng đó thì sang thẳng trang Mức dùng - đỡ phải đi tìm trong rail.
document.addEventListener("click", (e) => {
  const hit = e.target && e.target.closest && e.target.closest("[data-usage-goto]");
  if (!hit) return;
  try { window.Alpine.store("nav").go(hit.dataset.usageGoto); } catch (err) {}
});

// Nút thu nhỏ / mở to hộp MỨC DÙNG (nhớ trạng thái qua localStorage).
(function initUsageToggle() {
  const box = document.getElementById("usageFloat"), btn = document.getElementById("usageToggle");
  if (!box || !btn) return;
  const apply = (col) => { box.classList.toggle("collapsed", col); btn.textContent = col ? "▸" : "▾"; };
  apply(localStorage.getItem("javis.usageCollapsed") === "1");
  btn.onclick = () => {
    const col = !box.classList.contains("collapsed");
    apply(col);
    try { localStorage.setItem("javis.usageCollapsed", col ? "1" : "0"); } catch (e) {}
  };
})();

// ============================================
// Auth (đăng nhập) + Settings
// ============================================
const authOverlay = document.getElementById("authOverlay");
const settingsOverlay = document.getElementById("settingsOverlay");
let _settingsCache = null;

async function initAuth() {
  try {
    const s = await (await fetch("/auth/status")).json();
    if (s.auth_required && !s.authed) {
      authOverlay.classList.add("open");   // chặn cho tới khi đăng nhập
    }
  } catch (e) {}
}

// Gọi /auth/status với vài lần thử lại - app "Thêm vào màn hình chính" trên iPhone khởi
// động NGUỘI mỗi lần mở lại (tiến trình mạng mới tinh, không như tab Safari giữ ấm), nên
// lần gọi đầu hay timeout/lỗi trong lúc mạng chưa kịp lên. Trả về null (KHÔNG PHẢI {})
// khi hỏi mãi vẫn không được, để bên gọi phân biệt "chưa rõ" với "chắc chắn chưa đăng nhập".
async function _fetchAuthStatus(retries = 3, delayMs = 500) {
  for (let i = 0; i < retries; i++) {
    try {
      const r = await fetch("/auth/status");
      if (r.ok) return await r.json();
    } catch (e) {}
    if (i < retries - 1) await new Promise((res) => setTimeout(res, delayMs));
  }
  return null;
}

// Cổng đăng nhập THỐNG NHẤT (thay initSetup+initAuth ở boot):
// - đã đăng nhập (hoặc local không bắt buộc) → onboarding tùy chọn.
// - public/đã đặt mật khẩu mà CHƯA có tài khoản → ÉP wizard tạo tài khoản (mật khẩu bắt buộc).
// - đã có tài khoản mà chưa đăng nhập → màn đăng nhập.
let _wizardMandatory = false;
async function initAuthGate() {
  const s = await _fetchAuthStatus();
  // null = hỏi server thất bại hẳn (mất mạng thật) - ĐỪNG ép màn đăng nhập lên trong lúc
  // cookie phiên rất có thể vẫn còn hợp lệ, chỉ là chưa hỏi được. Cứ để nguyên UI, mọi lệnh
  // gọi API thật sự (chat, file...) tự lộ ra nếu phiên đã hết hạn thật.
  if (!s) return;
  if (s.authed) { initSetup(); return; }
  if (s.needs_setup) {
    _wizardMandatory = !!s.require_login;
    const wz = document.getElementById("setupWizard");
    if (!wz) { authOverlay.classList.add("open"); return; }
    if (_wizardMandatory) {
      const pass = document.getElementById("wzPass"); if (pass) pass.required = true;
      const tw = document.getElementById("wzTokenWrap"); if (tw) tw.style.display = "";
      const note = document.getElementById("wzErr"); if (note) note.textContent = "Đặt tài khoản + mật khẩu (≥8 ký tự) + MÃ THIẾT LẬP để bảo vệ VMOS trên server công khai.";
    }
    wz.classList.add("open");
  } else {
    authOverlay.classList.add("open");
    // Prefill đúng tên máy (tenant thường ≠ admin) — hết lỗi “sai MK” vì gõ nhầm tài khoản.
    const u = document.getElementById("authUser");
    if (u && s.username && !u.value.trim()) u.value = String(s.username);
  }
}
document.getElementById("authSubmit").addEventListener("click", async () => {
  const codeWrap = document.getElementById("authCodeWrap");
  const codeInp = document.getElementById("authCode");
  const fd = new FormData();
  fd.append("username", document.getElementById("authUser").value.trim());
  // Strip khoảng trắng ẩn (paste/bàn phím) — khớp server clean_password.
  fd.append("password", (document.getElementById("authPass").value || "").trim());
  if (codeInp && codeInp.value.trim()) fd.append("code", codeInp.value.trim());
  const err = document.getElementById("authErr"); err.textContent = "";
  try {
    const r = await fetch("/auth/login", { method: "POST", body: fd });
    const d = await r.json();
    if (d.ok) { markFreshLogin(); location.reload(); return; }
    // needs_2fa = mật khẩu ĐÚNG rồi, chỉ còn thiếu mã. Hiện ô mã và đưa con trỏ vào đó luôn,
    // đừng bắt người ta tự nhận ra là có thêm một ô mới xuất hiện bên dưới.
    if (d.needs_2fa && codeWrap) {
      codeWrap.style.display = "";
      if (codeInp) { codeInp.value = ""; codeInp.focus(); }
    }
    if (d.hint_username) {
      const u = document.getElementById("authUser");
      if (u && (!u.value.trim() || u.value.trim().toLowerCase() === "admin")) {
        u.value = String(d.hint_username);
      }
    }
    err.textContent = d.error || "Đăng nhập thất bại";
  } catch (e) { err.textContent = "Lỗi mạng"; }
});
["authPass", "authCode"].forEach((id) => {
  const el = document.getElementById(id);
  if (el) el.addEventListener("keydown", (e) => { if (e.key === "Enter") document.getElementById("authSubmit").click(); });
});

// ---- Settings ----
// Ô "Model Claude (khi dùng CLI)" nạp danh sách từ server thay vì ba lựa chọn ghi cứng trong
// index.html. Ghi cứng là một cái bẫy im lặng: dòng model mới (Fable) không có trong ô, mà
// gán `select.value` một giá trị không có option thì trình duyệt lặng lẽ nhả về "" - tức mở
// Cài đặt rồi bấm Lưu là model đang chạy bị đổi về Mặc định mà không ai nói gì.
async function loadClaudeModels(cur) {
  const sel = document.getElementById("setClaudeModel");
  if (!sel) return;
  let ids = [];
  try {
    const d = await (await fetch("/provider/models?provider=anthropic-cli")).json();
    ids = d.models || [];
  } catch (e) {}
  if (cur && ids.indexOf(cur) < 0) ids.unshift(cur);   // model đang chạy luôn phải có mặt
  const nhan = (id) => id.charAt(0).toUpperCase() + id.slice(1);
  sel.innerHTML = '<option value="">Mặc định</option>'
    + ids.map((id) => `<option value="${id}">${nhan(id)}</option>`).join("");
  sel.value = cur || "";
}

async function openSettings() {
  settingsOverlay.classList.add("open");
  try {
    const s = await (await fetch("/settings")).json();
    _settingsCache = s;
    document.getElementById("setWsName").value = s.workspace_name || "";
    document.getElementById("setEngine").value = (s.model && s.model.engine) || "cli";
    await loadClaudeModels((s.model && s.model.claude_model) || "");
    loadOrModels((s.model && s.model.openrouter_model) || "");
    document.getElementById("setKeyHint").textContent = (s.model && s.model.openrouter_key_set) ? "(đã lưu " + s.model.openrouter_key + ")" : "(chưa có)";
    document.getElementById("setTgEnabled").checked = !!(s.telegram && s.telegram.enabled);
    document.getElementById("setTgChat").value = (s.telegram && s.telegram.chat_id) || "";
    document.getElementById("setTgHint").textContent = (s.telegram && s.telegram.token_set) ? "(đã lưu " + s.telegram.token + ")" : "(chưa có)";
    refreshTgStatus();
    await refreshAuthRow();
  } catch (e) {}
}
// Đổ trạng thái tài khoản vào khối #quickSet. Đọc /auth/status chứ không dựa vào _settingsCache:
// khối này còn được NHÚNG sang trang Cài đặt của console (console.js renderSettings) mà đường đó
// KHÔNG đi qua openSettings(), nên cache rỗng - và cache rỗng thì nút Lưu tưởng là "chưa có tài
// khoản" rồi đi nhầm sang /auth/setup, nhận 400 "Đã có tài khoản". Đó đúng là lỗi bấm-Lưu-không-ăn.
async function refreshAuthRow() {
  const st = document.getElementById("setAuthState");
  if (!st) return false;
  let a = {};
  try { a = await (await fetch("/auth/status")).json(); } catch (e) { return false; }
  const co = !a.needs_setup;
  st.innerHTML = co
    ? ic("check", { cls: "ic-ok" }) + " Đã đặt mật khẩu - đăng nhập bắt buộc."
    : ic("triangle-alert", { cls: "ic-warn" }) + " Chưa đặt mật khẩu - ai mở trang cũng dùng được. Đặt mật khẩu trước khi lên VPS.";
  const u = document.getElementById("setAuthUser");
  if (u && a.username) u.value = a.username;
  const cur = document.getElementById("setAuthCur");
  const curLbl = document.getElementById("setAuthCurLbl");
  if (cur) { cur.hidden = !co; if (!co) cur.value = ""; }
  if (curLbl) curLbl.hidden = !co;
  const p = document.getElementById("setAuthPass");
  if (p) p.placeholder = co ? "Mật khẩu mới (để trống nếu chỉ đổi tên)" : "Đặt mật khẩu (tối thiểu 8 ký tự)";
  return co;
}
window.__javisRefreshAuthRow = refreshAuthRow;
function _saveSetting(section, dataObj, btn) {
  const fd = new FormData();
  fd.append("section", section);
  fd.append("data", JSON.stringify(dataObj));
  const old = btn.textContent; btn.disabled = true; btn.textContent = "Đang lưu...";
  return fetch("/settings", { method: "POST", body: fd }).then(r => r.json()).then(d => {
    btn.innerHTML = d.ok ? ic("check", { cls: "ic-ok" }) + " Đã lưu" : (ic("triangle-alert", { cls: "ic-warn" }) + " " + escapeHtml(d.error || "lỗi"));
    setTimeout(() => { btn.textContent = old; btn.disabled = false; }, 1500);
    return d;
  }).catch(() => { btn.textContent = old; btn.disabled = false; });
}
if (document.getElementById("settingsBtn")) {
  document.getElementById("settingsBtn").addEventListener("click", openSettings);
  document.getElementById("settingsClose").addEventListener("click", () => settingsOverlay.classList.remove("open"));
  settingsOverlay.addEventListener("click", (e) => { if (e.target === settingsOverlay) settingsOverlay.classList.remove("open"); });

  document.getElementById("saveGeneral").addEventListener("click", (e) => {
    _saveSetting("general", { workspace_name: document.getElementById("setWsName").value.trim() }, e.target)
      .then(() => { (() => { const n = document.getElementById("setWsName").value.trim() || "VMOS"; const wn=document.getElementById("workspaceName"); if(wn) wn.textContent=n; const bt=document.querySelector(".brand-text"); if(bt) bt.textContent=n; document.title=n; })(); });
  });
  document.getElementById("saveModel").addEventListener("click", (e) => {
    const sel = document.getElementById("setOrModelSel");
    const orModel = (sel.value === "__custom__") ? document.getElementById("setOrModel").value.trim() : sel.value;
    const d = { engine: document.getElementById("setEngine").value, claude_model: document.getElementById("setClaudeModel").value, openrouter_model: orModel };
    const k = document.getElementById("setOrKey").value.trim(); if (k) d.openrouter_key = k;
    _saveSetting("model", d, e.target).then(() => { document.getElementById("setOrKey").value = ""; openSettings(); });
  });
  // Dropdown model OpenRouter: chọn custom → hiện ô nhập tay
  document.getElementById("setOrModelSel").addEventListener("change", (e) => {
    document.getElementById("setOrModel").style.display = (e.target.value === "__custom__") ? "block" : "none";
  });
  document.getElementById("loadModelsBtn").addEventListener("click", (e) => {
    e.preventDefault();
    const cur = document.getElementById("setOrModelSel").value;
    loadOrModels(cur === "__custom__" ? document.getElementById("setOrModel").value.trim() : cur, true);
  });
  document.getElementById("saveTelegram").addEventListener("click", (e) => {
    document.getElementById("setTgEnabled").checked = true;   // "Lưu & bật" = luôn bật
    const d = { enabled: true, chat_id: document.getElementById("setTgChat").value.trim() };
    const t = document.getElementById("setTgToken").value.trim(); if (t) d.token = t;
    _saveSetting("telegram", d, e.target).then((res) => {
      if (res && res.ok === false) {
        const st = document.getElementById("setTgStatus");
        if (st && res.error) st.textContent = res.error;
        return;
      }
      document.getElementById("setTgToken").value = "";
      setTimeout(() => { openSettings(); refreshTgStatus(); }, 600);
    });
  });
  // Toggle bật/tắt tức thì (off → dừng bot, on → chạy lại)
  document.getElementById("setTgEnabled").addEventListener("change", async (ev) => {
    const fd = new FormData(); fd.append("section", "telegram"); fd.append("data", JSON.stringify({ enabled: ev.target.checked }));
    try { await fetch("/settings", { method: "POST", body: fd }); } catch (e) {}
    setTimeout(refreshTgStatus, 600);
  });
  document.getElementById("testTelegram").addEventListener("click", async (e) => {
    const btn = e.target; btn.disabled = true; const old = btn.textContent; btn.textContent = "Đang gửi...";
    try {
      const r = await (await fetch("/telegram/test", { method: "POST" })).json();
      btn.innerHTML = r.ok
        ? (r.total > 1 ? `${ic("check", { cls: "ic-ok" })} Đã gửi ${Number(r.sent) || 0}/${Number(r.total) || 0} ID` + (r.error ? " (có lỗi)" : "") : ic("check", { cls: "ic-ok" }) + " Đã gửi (xem Telegram)")
        : (ic("triangle-alert", { cls: "ic-warn" }) + " " + escapeHtml(r.error || "lỗi"));
    } catch (e) { btn.innerHTML = ic("triangle-alert", { cls: "ic-warn" }) + " lỗi mạng"; }
    setTimeout(() => { btn.textContent = old; btn.disabled = false; }, 2500);
  });
  document.getElementById("savePassword").addEventListener("click", async (e) => {
    const user = document.getElementById("setAuthUser").value.trim();
    const pass = document.getElementById("setAuthPass").value;
    const curEl = document.getElementById("setAuthCur");
    const btn = e.target; const old = btn.textContent;
    const bao = (ok, msg) => {
      btn.innerHTML = (ok ? ic("check", { cls: "ic-ok" }) : ic("triangle-alert", { cls: "ic-warn" })) + " " + escapeHtml(msg);
      btn.disabled = false;
      setTimeout(() => { btn.textContent = old; }, 3000);
    };
    // Hỏi trạng thái TƯƠI ngay lúc bấm. Trang Cài đặt của console nhúng khối này mà không gọi
    // openSettings(), nên tin vào _settingsCache là đi nhầm nhánh và bấm Lưu không ăn.
    let hasPw = false;
    try { hasPw = !(await (await fetch("/auth/status")).json()).needs_setup; }
    catch (err) { bao(false, "Không đọc được trạng thái đăng nhập."); return; }
    btn.disabled = true; btn.textContent = "Đang lưu...";
    if (!hasPw) {
      // Lần đầu đặt mật khẩu → /auth/setup (cấp cookie luôn)
      if (!pass || pass.length < 8) { bao(false, "Mật khẩu tối thiểu 8 ký tự."); return; }
      const fd = new FormData(); fd.append("username", user || "admin"); fd.append("password", pass);
      try {
        const d = await (await fetch("/auth/setup", { method: "POST", body: fd })).json();
        bao(!!d.ok, d.ok ? "Đã đặt mật khẩu" : (d.error || "lỗi"));
        if (d.ok) { document.getElementById("setAuthPass").value = ""; openSettings(); }
      } catch (err) { bao(false, "lỗi mạng"); }
      return;
    }
    // Đã có tài khoản → ĐỔI qua /auth/password (đòi mật khẩu hiện tại). /auth/setup là đường
    // lần-đầu, gọi nó ở đây chỉ nhận về "Đã có tài khoản - hãy đăng nhập".
    const cur = curEl ? curEl.value : "";
    if (!cur) { bao(false, "Nhập mật khẩu hiện tại."); return; }
    if (pass && pass.length < 8) { bao(false, "Mật khẩu mới tối thiểu 8 ký tự."); return; }
    if (window.JAVIS_ORG_TENANT && pass && pass.length < 10) { bao(false, "Mật khẩu mới tối thiểu 10 ký tự, có chữ và số."); return; }
    if (!pass && !user) { bao(false, "Chưa đổi gì cả."); return; }
    const fd = new FormData();
    fd.append("current_password", cur); fd.append("username", user);
    if (pass) fd.append("password", pass);
    try {
      const d = await (await fetch("/auth/password", { method: "POST", body: fd })).json();
      bao(!!d.ok, d.ok ? (pass ? "Đã đổi mật khẩu" : "Đã đổi tên đăng nhập") : (d.error || "lỗi"));
      if (d.ok) {
        document.getElementById("setAuthPass").value = "";
        if (curEl) curEl.value = "";
        refreshAuthRow();
      }
    } catch (err) { bao(false, "lỗi mạng"); }
  });
  document.getElementById("logoutBtn").addEventListener("click", async () => {
    await fetch("/auth/logout", { method: "POST" }); location.reload();
  });
  document.getElementById("disableAuthBtn").addEventListener("click", async () => {
    if (!confirm("Tắt đăng nhập? Ai mở trang cũng dùng được (chỉ nên dùng khi chạy máy cá nhân, không phải VPS).")) return;
    await fetch("/auth/disable", { method: "POST" }); location.reload();
  });
}
// Lối thoát khi quên mật khẩu (trên màn đăng nhập)
if (document.getElementById("authForgot")) {
  document.getElementById("authForgot").addEventListener("click", () => {
    const r = document.getElementById("authResetInfo");
    r.style.display = r.style.display === "none" ? "block" : "none";
  });
}

// ---- OpenRouter: tải danh sách model động ----
let _orModelsLoaded = false;
async function loadOrModels(saved, force) {
  const sel = document.getElementById("setOrModelSel");
  const input = document.getElementById("setOrModel");
  if (!sel) return;
  if (!_orModelsLoaded || force) {
    sel.innerHTML = '<option value="__custom__">Nhập tên model khác (custom)…</option><option disabled>đang tải…</option>';
    try {
      const d = await (await fetch("/openrouter/models")).json();
      sel.innerHTML = '<option value="__custom__">Nhập tên model khác (custom)…</option>';
      (d.models || []).forEach(m => {
        const o = document.createElement("option");
        o.value = m.id; o.textContent = m.id;
        sel.appendChild(o);
      });
      _orModelsLoaded = (d.models || []).length > 0;
    } catch (e) {
      sel.innerHTML = '<option value="__custom__">Nhập tên model khác (custom)…</option>';
    }
  }
  // Chọn model đã lưu nếu có trong list, ngược lại dùng custom
  if (saved && [...sel.options].some(o => o.value === saved)) {
    sel.value = saved; input.style.display = "none";
  } else if (saved) {
    sel.value = "__custom__"; input.value = saved; input.style.display = "block";
  } else {
    sel.value = "__custom__"; input.style.display = "block";
  }
}

// ---- Bộ cài đặt lần đầu ----
function _fd(obj) { const f = new FormData(); Object.entries(obj).forEach(([k, v]) => f.append(k, v)); return f; }
async function initSetup() {
  try {
    const s = await (await fetch("/settings")).json();
    // Đã setup, đã có tài khoản, hoặc bị chặn auth (đang ở màn đăng nhập) → không hiện wizard
    if (s.setup_done || (s.auth && s.auth.has_password) || s.auth_required) return false;
    document.getElementById("wzWsName").value = s.workspace_name || "";
    document.getElementById("setupWizard").classList.add("open");
    return true;
  } catch (e) { return false; }
}
if (document.getElementById("wzFinish")) {
  document.getElementById("wzFinish").addEventListener("click", async () => {
    const err = document.getElementById("wzErr"); err.textContent = "";
    const ws = document.getElementById("wzWsName").value.trim();
    const user = document.getElementById("wzUser").value.trim();
    const pass = document.getElementById("wzPass").value;
    const prov = (document.querySelector('input[name="wzprov"]:checked') || {}).value || "anthropic-cli";
    const btn = document.getElementById("wzFinish"); btn.disabled = true; btn.textContent = "Đang lưu…";
    // Ô mã thiết lập nằm ở mục 2, còn nút bấm và dòng báo lỗi nằm tít dưới đáy. Bỏ trống rồi
    // bấm thì người dùng chỉ thấy một dòng đỏ ở đáy, không thấy ô nào đang trống - có người
    // còn không biết là CÓ một ô như vậy. Nên khi lỗi phải KÉO MÀN HÌNH tới đúng ô đó.
    const _soiOTrong = (o, cau) => {
      err.textContent = cau;
      btn.disabled = false; btn.textContent = "Bắt đầu dùng VMOS →";
      if (o) { try { o.scrollIntoView({ block: "center", behavior: "smooth" }); o.focus(); } catch (e) {} }
    };
    if (_wizardMandatory && !pass) {
      return _soiOTrong(document.getElementById("wzPass"),
                        "Bắt buộc đặt mật khẩu khi chạy trên server công khai.");
    }
    // Chặn ngay ở đây thay vì để server trả 403: cùng một câu lỗi, nhưng người dùng thấy con
    // trỏ nhảy vào đúng ô đang trống nên hiểu ngay phải làm gì.
    const _tokO = document.getElementById("wzToken");
    if (_wizardMandatory && _tokO && !_tokO.value.trim()) {
      return _soiOTrong(_tokO, "Thiếu MÃ THIẾT LẬP. Lấy mã bằng lệnh ngay dưới ô này, "
                               + "rồi dán chuỗi đó vào đây.");
    }
    try {
      if (pass) {
        const d = await (await fetch("/auth/setup", { method: "POST", body: _fd({ username: user || "admin", password: pass, setup_token: _tokO ? _tokO.value.trim() : "" }) })).json();
        // Server từ chối vì mã sai (403) thì cũng kéo về đúng ô mã, đừng để người dùng tự dò.
        if (!d.ok) { return _soiOTrong(/MÃ THIẾT LẬP/i.test(d.error || "") ? _tokO : null,
                                       d.error || "Đặt mật khẩu lỗi"); }
      }
      await fetch("/settings", { method: "POST", body: _fd({ section: "general", data: JSON.stringify({ workspace_name: ws, setup_done: true }) }) });
      const _PM = {
        "anthropic-cli": "sonnet", "openai-oauth": "gpt-5.5", "openrouter": "openai/gpt-4o-mini",
        "openai": "gpt-4o-mini", "anthropic-api": "claude-sonnet-4-6",
        "gemini": "gemini-2.5-flash", "deepseek": "deepseek-v4-flash",
      };
      const _KEYS = {
        openrouter: "openrouter_key", openai: "openai_api_key", "anthropic-api": "anthropic_api_key",
        gemini: "gemini_api_key", deepseek: "deepseek_api_key",
      };
      const _mp = { main: { provider: prov, model: _PM[prov] || "sonnet" } };
      const _ork = (document.getElementById("wzOrKeyInput") || {}).value;
      const _kf = _KEYS[prov];
      if (_kf && _ork && _ork.trim()) _mp[_kf] = _ork.trim();
      await fetch("/settings", { method: "POST", body: _fd({ section: "model", data: JSON.stringify(_mp) }) });
      markFreshLogin(); location.reload();
    } catch (e) { err.textContent = "Lỗi mạng"; btn.disabled = false; btn.textContent = "Bắt đầu dùng VMOS →"; }
  });
}

// Wizard - chọn nhà cung cấp (card radio) + hiện ô key OpenRouter + gợi ý cách kết nối
(function () {
  const cards = document.querySelectorAll("#wzProv .wz-card");
  if (!cards.length) return;
  const orKey = document.getElementById("wzOrKey");
  const hint = document.getElementById("wzProvHint");
  const HINTS = {
    "anthropic-cli": "Sau khi vào: đăng nhập Claude 1 lần - chạy <code>claude auth login --claudeai</code> trong terminal (Hostinger: App terminal).",
    "openai-oauth": "Sau khi vào: mục <b>Models</b> → đăng nhập ChatGPT (hoặc <code>codex login</code> trong terminal).",
    "openrouter": "Lấy key tại <a href='https://openrouter.ai/keys' target='_blank' style='color:var(--link-ink)'>openrouter.ai/keys</a> rồi dán ở trên (hoặc sau ở Models).",
    "openai": "Lấy key tại <a href='https://platform.openai.com/api-keys' target='_blank' style='color:var(--link-ink)'>platform.openai.com</a> rồi dán ở trên.",
    "anthropic-api": "Lấy key tại <a href='https://console.anthropic.com/settings/keys' target='_blank' style='color:var(--link-ink)'>console.anthropic.com</a> rồi dán ở trên.",
    "gemini": "Lấy key tại <a href='https://aistudio.google.com/apikey' target='_blank' style='color:var(--link-ink)'>Google AI Studio</a> rồi dán ở trên.",
    "deepseek": "Lấy key tại <a href='https://platform.deepseek.com/api_keys' target='_blank' style='color:var(--link-ink)'>platform.deepseek.com</a> rồi dán ở trên.",
  };
  const KEY_LABELS = {
    openrouter: "OpenRouter API key", openai: "OpenAI API key", "anthropic-api": "Anthropic API key",
    gemini: "Gemini API key", deepseek: "DeepSeek API key",
  };
  function pick(prov) {
    cards.forEach(c => c.classList.toggle("sel", c.dataset.prov === prov));
    const r = document.querySelector('input[name="wzprov"][value="' + prov + '"]'); if (r) r.checked = true;
    const needsKey = ["openrouter", "openai", "anthropic-api", "gemini", "deepseek"].includes(prov);
    if (orKey) orKey.style.display = needsKey ? "" : "none";
    const lbl = document.getElementById("wzOrKeyLabel");
    if (lbl) lbl.innerHTML = (KEY_LABELS[prov] || "API key") + " <span class=\"dim\">(có thể dán sau ở Models)</span>";
    if (hint) hint.innerHTML = HINTS[prov] || "";
  }
  cards.forEach(c => c.addEventListener("click", () => pick(c.dataset.prov)));
  pick("anthropic-cli");
})();

// ============================================
// Boot
// ============================================
initAuthGate();
refreshUsage();
connect();
initStarfield();
initGraph().then(connectGraphWatch).catch(connectGraphWatch);
pumpAudioLevel();
loadMemStats();
loadBrainStats();
checkVault();
// Boot khung chat:
// - Đăng nhập mới (cờ javis.freshLogin): khung trống → đỡ nối mạch/ngữ cảnh cũ (Antigravity…).
//   Chat cũ vẫn mở được từ Lịch sử.
// - F5 / mở tab khi đã đăng nhập: khôi phục hội thoại đang dở từ localStorage như trước.
bootChatView();
// File ghim sống qua F5 luôn - tải lại trang mà mất file đang làm việc thì đúng cái phiền
// mà khôi phục hội thoại ở trên sinh ra để tránh.
_pinRestore();
renderChips();

// ============================================
// "Mở như app" (cài PWA) - desktop lẫn Android, không chỉ mobile.
// Chrome/Edge bắn beforeinstallprompt khi manifest đủ điều kiện cài (icon PNG vuông có
// sizes - xem manifest.json). Giữ event lại rồi hiện nút trên thanh trạng thái; bấm nút
// mới bung hộp cài của trình duyệt. Safari/Firefox không có event → nút không hiện,
// iOS vẫn đi đường Share → Thêm vào màn hình chính như cũ.
// ============================================
(() => {
  const btn = document.getElementById("installAppBtn");
  if (!btn) return;
  let deferredPrompt = null;
  const daLaApp = () => {
    try {
      return window.matchMedia("(display-mode: standalone)").matches
        || window.navigator.standalone === true;   // iOS standalone cũ
    } catch (e) { return false; }
  };
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();   // chặn mini-infobar tự bung trên Android, để nút của mình chủ động
    deferredPrompt = e;
    if (!daLaApp()) btn.hidden = false;
  });
  btn.addEventListener("click", async () => {
    if (!deferredPrompt) return;
    deferredPrompt.prompt();
    try { await deferredPrompt.userChoice; } catch (e) {}
    deferredPrompt = null;
    btn.hidden = true;   // từ chối thì trình duyệt sẽ bắn lại event ở phiên sau, nút tự hiện lại
  });
  window.addEventListener("appinstalled", () => { deferredPrompt = null; btn.hidden = true; });
  // Mở cho install-nudge.js dùng chung ĐÚNG một event beforeinstallprompt này. Trình duyệt
  // chỉ bắn nó MỘT lần mỗi phiên và chỉ dùng lại được một lần, nên hai nơi cùng bắt là một
  // nơi mất - phải đi qua cùng một chỗ giữ.
  window.JavisInstall = {
    daLaApp: daLaApp,
    coHopCai: () => !!deferredPrompt,
    moHopCai: async () => {
      if (!deferredPrompt) return false;
      deferredPrompt.prompt();
      let ket = null;
      try { ket = await deferredPrompt.userChoice; } catch (e) {}
      deferredPrompt = null;
      btn.hidden = true;
      return !!(ket && ket.outcome === "accepted");
    },
  };
})();
