const $ = (id) => document.getElementById(id);

function makeChatId() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  return `chat-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function createChat(number) {
  const id = makeChatId();
  return {
    id,
    title: `Chat ${number}`,
    history: [],
    messages: [],
    selectedFileIds: [],
    web: { chatId: id, permission: false, used: 0, limit: 4 },
    draft: "",
    subject: "Mathematics",
    level: "AS Level",
    topic: "General mathematics",
    timer: { elapsedMs: 0, startedAt: 0 },
  };
}

const firstChat = createChat(1);
const state = {
  deviceId: "",
  profile: { chatbotId: "", displayName: "", emailPresent: false, phonePresent: false, contactVerified: false },
  storage: { files: [], used_bytes: 0, max_bytes: 1536 * 1024 * 1024, warning_bytes: 600 * 1024 * 1024, warning_active: false },
  status: { free_web_search: true, local_solver: false, local_pdf: false, web_search_limit: 4, max_live_chats: 8 },
  elements: [],
  chats: [firstChat],
  activeChatId: firstChat.id,
  language: localStorage.getItem("tutor_chatbot_language") || "en",
  inputEncoding: localStorage.getItem("tutor_chatbot_input_encoding") || "auto",
  appName: localStorage.getItem("tutor_chatbot_app_name") || "tutor Chatbot",
  storageWarningDismissed: false,
};

const pageTitles = {
  tutor: "Ask the Tutor",
  files: "Your PDF Library",
  graph: "Explore Mathematics Visually",
  periodic: "Explore the Periodic Table",
  practice: "Practise with Guidance",
  about: "Settings & Storage",
};

const topics = {
  Mathematics: [
    "General mathematics",
    "Algebra and equations",
    "Functions and graphs",
    "Trigonometry",
    "Differentiation",
    "Integration",
    "Mechanics",
    "Probability and statistics",
    "Vectors",
  ],
  Physics: [
    "General physics",
    "Measurements and units",
    "Motion",
    "Forces",
    "Energy and power",
    "Momentum",
    "Waves",
    "Electricity",
    "Thermal physics",
    "Fields",
    "Nuclear physics",
  ],
  Chemistry: [
    "General chemistry",
    "Atomic structure",
    "Amounts of substance",
    "Bonding and structure",
    "Energetics",
    "Kinetics",
    "Equilibria",
    "Acids, bases and buffers",
    "Redox and electrochemistry",
    "Periodicity",
    "Inorganic chemistry",
    "Organic chemistry",
    "Analytical chemistry",
  ],
  Biology: [
    "General biology",
    "Cell structure",
    "Biological molecules",
    "Enzymes",
    "Cell membranes and transport",
    "Cell division",
    "Plant transport",
    "Human transport",
    "Gas exchange",
    "Respiration",
    "Photosynthesis",
    "Homeostasis",
    "Coordination and response",
    "Inheritance",
    "Variation and evolution",
    "Ecology",
    "Biotechnology",
    "Immunity and disease",
  ],
};

const practiceQuestions = [
  {
    categories: ["maths", "alevel"],
    tag: "AS mathematics",
    title: "Quadratic equation",
    question: "Solve 2x² - 7x + 3 = 0.",
    solution: "Factorise:\n2x² - 7x + 3 = (2x - 1)(x - 3).\n\nSet each factor to zero:\n2x - 1 = 0 gives x = 1/2.\nx - 3 = 0 gives x = 3.",
  },
  {
    categories: ["maths", "alevel"],
    tag: "AS calculus",
    title: "Chain rule",
    question: "Differentiate y = (2x + 5)³.",
    solution: "Let u = 2x + 5. Then y = u³.\n\ndy/du = 3u² and du/dx = 2.\n\ndy/dx = 3u² × 2 = 6(2x + 5)².",
  },
  {
    categories: ["maths", "igcse"],
    tag: "IGCSE algebra",
    title: "Rearrange a formula",
    question: "Make r the subject of A = πr².",
    solution: "Divide by π:\nr² = A/π.\n\nTake the positive square root for a radius:\nr = √(A/π).",
  },
  {
    categories: ["physics", "igcse"],
    tag: "IGCSE forces",
    title: "Newton's second law",
    question: "A 4 kg object accelerates at 3 m/s². Find the resultant force.",
    solution: "F = ma\nF = 4 × 3\nF = 12 N.",
  },
  {
    categories: ["physics", "igcse"],
    tag: "IGCSE waves",
    title: "Wave speed",
    question: "A wave has frequency 12 Hz and wavelength 2.5 m. Find its speed.",
    solution: "v = fλ\nv = 12 × 2.5\nv = 30 m/s.",
  },
  {
    categories: ["physics", "alevel"],
    tag: "A Level energy",
    title: "Kinetic energy",
    question: "A 1200 kg car travels at 18 m/s. Find its kinetic energy.",
    solution: "Eₖ = 1/2 mv²\nEₖ = 0.5 × 1200 × 18²\nEₖ = 194,400 J = 194 kJ (3 s.f.).",
  },
  {
    categories: ["chemistry", "alevel"],
    tag: "A Level stoichiometry",
    title: "Balance an equation",
    question: "Balance Fe + O₂ → Fe₂O₃.",
    solution: "Count Fe and O atoms on each side.\nChoose 2Fe₂O₃ to make 6 oxygen atoms.\nUse 3O₂ for 6 oxygen atoms and 4Fe for 4 iron atoms.\n\n4Fe + 3O₂ → 2Fe₂O₃.",
  },
  {
    categories: ["chemistry", "alevel"],
    tag: "A Level amounts",
    title: "Molar mass",
    question: "Calculate the molar mass of H₂SO₄.",
    solution: "Mᵣ = 2(1.008) + 32.06 + 4(15.999)\nMᵣ = 98.072 g mol⁻¹\n≈ 98.1 g mol⁻¹.",
  },
  {
    categories: ["chemistry", "alevel"],
    tag: "A Level acids",
    title: "Calculate pH",
    question: "Find the pH when [H⁺] = 1.0 × 10⁻³ mol dm⁻³.",
    solution: "pH = −log₁₀[H⁺]\npH = −log₁₀(1.0 × 10⁻³)\npH = 3.00.",
  },
  {
    categories: ["biology", "igcse"],
    tag: "IGCSE microscopy",
    title: "Magnification",
    question: "A cell image is 48 mm long and the actual cell is 60 µm long. Calculate magnification.",
    solution: "Convert 48 mm to 48,000 µm.\nMagnification = image size ÷ actual size\n= 48,000 ÷ 60\n= ×800.",
  },
  {
    categories: ["biology", "alevel"],
    tag: "A Level genetics",
    title: "Hardy–Weinberg",
    question: "The recessive phenotype frequency is 0.09. Calculate p, q and the carrier frequency.",
    solution: "q² = 0.09, so q = 0.30.\np = 1 − q = 0.70.\nCarrier frequency = 2pq = 2 × 0.70 × 0.30 = 0.42.",
  },
  {
    categories: ["biology", "alevel"],
    tag: "A Level statistics",
    title: "Chi-squared",
    question: "Calculate chi-squared for observed 315, 108 and expected 317.25, 105.75.",
    solution: "χ² = Σ((O−E)²/E)\n= (315−317.25)²/317.25 + (108−105.75)²/105.75\n≈ 0.064.\nWith 1 degree of freedom, this is below 3.841 at p = 0.05.",
  },
];


async function api(path, options = {}) {
  const response = await fetch(path, { credentials: "same-origin", ...options });
  let data = {};
  try { data = await response.json(); }
  catch { data = { error: `Unexpected server response (${response.status}).` }; }
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
  return data;
}

function activeChat() {
  return state.chats.find((chat) => chat.id === state.activeChatId) || state.chats[0];
}

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 MB";
  const units = ["B", "KB", "MB", "GB"];
  let value = bytes;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) { value /= 1024; index += 1; }
  return `${value >= 10 || index === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[index]}`;
}

const pageTitlesMM = {
  tutor: "ဆရာကို မေးရန်", files: "PDF စာကြည့်တိုက်", graph: "သင်္ချာဂရပ်ခန်း",
  periodic: "ဒြပ်စင်အလှည့်ကျဇယား", practice: "လေ့ကျင့်ခန်း", about: "ဆက်တင်နှင့် သိုလှောင်မှု",
};

function cleanAppName(value) {
  return String(value || "").replace(/[\u0000-\u001f\u007f]/g, "").replace(/\s+/g, " ").trim().slice(0, 40);
}

function titleForView(viewName) {
  if (viewName === "about") return state.language === "mm" ? "ဆက်တင်နှင့် သိုလှောင်မှု" : "Settings & Storage";
  return state.language === "mm" ? (pageTitlesMM[viewName] || state.appName) : (pageTitles[viewName] || state.appName);
}

function applyAppName(value = state.appName, persist = false) {
  const name = cleanAppName(value) || "tutor Chatbot";
  state.appName = name;
  if (persist) localStorage.setItem("tutor_chatbot_app_name", name);
  document.title = `${name} · Local Tutor`;
  if ($("loginTitle")) $("loginTitle").textContent = name;
  if ($("appBrandName")) $("appBrandName").textContent = name;
  if ($("deviceIdLabel")) $("deviceIdLabel").textContent = state.language === "mm" ? "ဤကွန်ပျူတာ၏ Device ID" : "This computer's Device ID";
  if ($("appNameInput")) $("appNameInput").value = name;
  const activeView = document.querySelector(".view.active")?.id || "tutor";
  if ($("pageTitle")) $("pageTitle").textContent = titleForView(activeView);
}

const languageText = {
  en: {
    nav: { tutor: "Tutor", files: "PDF Library", graph: "Graph Lab", periodic: "Periodic Table", practice: "Practice", about: "Settings" },
    localSolver: "Local solver", freeWeb: "Free web", storage: "Local storage", signOut: "Sign out",
    language: "Language", input: "Input", timer: "Study timer", start: "Start", stop: "Stop", reset: "Reset",
    newChat: "＋ New chat", ready: "Ready", working: "Working", question: "Your question",
    placeholder: "Example: A 4 kg object accelerates at 3 m/s². Find the force and show the variables.",
    send: "Send question", clear: "Clear", permission: "Allow web search for this chat", nextSearch: "Use 1 search for the next question",
  },
  mm: {
    nav: { tutor: "ဆရာ", files: "PDF စာကြည့်တိုက်", graph: "ဂရပ်ခန်း", periodic: "ဒြပ်စင်ဇယား", practice: "လေ့ကျင့်", about: "ဆက်တင်" },
    localSolver: "စက်တွင်းတွက်ချက်မှု", freeWeb: "အခမဲ့ဝဘ်", storage: "စက်တွင်းသိုလှောင်မှု", signOut: "ထွက်ရန်",
    language: "ဘာသာစကား", input: "စာရိုက်စနစ်", timer: "လေ့လာချိန်", start: "စတင်", stop: "ရပ်", reset: "ပြန်စ",
    newChat: "＋ ချတ်အသစ်", ready: "အဆင်သင့်", working: "တွက်ချက်နေသည်", question: "မေးခွန်း",
    placeholder: "ဥပမာ - ဒြပ်ထု 4 kg နှင့် အရှိန်မြှင့် 3 m/s² ဖြစ်လျှင် အင်အားကို တွက်ပါ။",
    send: "မေးခွန်းပို့ရန်", clear: "ရှင်းရန်", permission: "ဤချတ်အတွက် ဝဘ်ရှာဖွေခွင့်ပြုရန်", nextSearch: "နောက်မေးခွန်းအတွက် ရှာဖွေမှု ၁ ကြိမ်သုံးရန်",
  },
};

function applyLanguage(language = state.language) {
  state.language = language === "mm" ? "mm" : "en";
  localStorage.setItem("tutor_chatbot_language", state.language);
  document.documentElement.lang = state.language === "mm" ? "my" : "en";
  const t = languageText[state.language];
  document.querySelectorAll(".nav-btn").forEach((button) => { button.textContent = t.nav[button.dataset.view] || button.textContent; });
  const activeView = document.querySelector(".view.active")?.id || "tutor";
  $("pageTitle").textContent = titleForView(activeView);
  document.querySelector(".sidebar-status .status-line:nth-child(1) span").textContent = t.localSolver;
  document.querySelector(".sidebar-status .status-line:nth-child(2) span").textContent = t.freeWeb;
  document.querySelector(".storage-mini span").textContent = t.storage;
  $("logoutButton").textContent = t.signOut;
  $("languageLabel").textContent = t.language;
  $("encodingLabel").textContent = t.input;
  document.querySelector(".timer-card span").textContent = t.timer;
  $("timerStart").textContent = t.start;
  $("timerStop").textContent = t.stop;
  $("timerReset").textContent = t.reset;
  $("newChatButton").textContent = t.newChat;
  document.querySelector("label[for='questionInput']").textContent = t.question;
  $("questionInput").placeholder = t.placeholder;
  $("askTutorButton").textContent = t.send;
  $("clearQuestionButton").textContent = t.clear;
  $("webPermission").parentElement.lastChild.textContent = ` ${t.permission}`;
  $("webSearchNext").parentElement.lastChild.textContent = ` ${t.nextSearch}`;
  $("languageSelect").value = state.language;
  if ($("loginLanguageSelect")) $("loginLanguageSelect").value = state.language;
  applyAppName(state.appName);
  renderChatTabs();
  renderChatLog();
}

function switchView(viewName) {
  document.querySelectorAll(".view").forEach((view) => view.classList.toggle("active", view.id === viewName));
  document.querySelectorAll(".nav-btn").forEach((button) => button.classList.toggle("active", button.dataset.view === viewName));
  $("pageTitle").textContent = titleForView(viewName);
  if (viewName === "graph") requestAnimationFrame(drawGraph);
  if (viewName === "periodic") renderPeriodicTable();
  if (viewName === "files") renderFileLibrary();
}

document.querySelectorAll(".nav-btn").forEach((button) => button.addEventListener("click", () => switchView(button.dataset.view)));

function updateTopics(preferred = null) {
  const subject = $("subjectSelect").value;
  const previous = preferred || $("topicSelect").value;
  $("topicSelect").replaceChildren();
  topics[subject].forEach((topic) => {
    const option = document.createElement("option");
    option.textContent = topic;
    option.value = topic;
    $("topicSelect").appendChild(option);
  });
  if (topics[subject].includes(previous)) $("topicSelect").value = previous;
  activeChat().subject = subject;
  activeChat().topic = $("topicSelect").value;
}

$("subjectSelect").addEventListener("change", () => updateTopics());
$("topicSelect").addEventListener("change", () => { activeChat().topic = $("topicSelect").value; });
$("levelSelect").addEventListener("change", () => { activeChat().level = $("levelSelect").value; });

function saveChatUI() {
  const chat = activeChat();
  chat.draft = $("questionInput").value;
  chat.subject = $("subjectSelect").value;
  chat.level = $("levelSelect").value;
  chat.topic = $("topicSelect").value;
  chat.web.permission = $("webPermission").checked;
}

function loadChatUI() {
  const chat = activeChat();
  $("subjectSelect").value = chat.subject;
  updateTopics(chat.topic);
  $("levelSelect").value = chat.level;
  $("questionInput").value = chat.draft || "";
  $("webPermission").checked = chat.web.permission;
  $("webSearchNext").checked = false;
  updateWebUI();
  renderSelectedFiles();
  renderChatLog();
  updateTimerUI();
  renderChatTabs();
}

function renderChatTabs() {
  if (!$("chatTabs")) return;
  $("chatTabs").replaceChildren();
  state.chats.forEach((chat, index) => {
    const wrap = document.createElement("div");
    wrap.className = `chat-tab ${chat.id === state.activeChatId ? "active" : ""}`;
    wrap.setAttribute("role", "tab");
    const choose = document.createElement("button");
    choose.type = "button";
    choose.className = "chat-tab-main";
    choose.textContent = chat.title || `Chat ${index + 1}`;
    choose.addEventListener("click", () => switchChat(chat.id));
    const close = document.createElement("button");
    close.type = "button";
    close.className = "chat-tab-close";
    close.textContent = "×";
    close.title = state.language === "mm" ? "ချတ်ပိတ်ရန်" : "Close chat";
    close.disabled = state.chats.length === 1;
    close.addEventListener("click", (event) => { event.stopPropagation(); closeChat(chat.id); });
    wrap.append(choose, close);
    $("chatTabs").appendChild(wrap);
  });
  $("chatLimitLabel").textContent = `${state.chats.length} / ${state.status.max_live_chats || 8} ${state.language === "mm" ? "ချတ်" : "live"}`;
  $("newChatButton").disabled = state.chats.length >= (state.status.max_live_chats || 8);
}

function switchChat(chatId) {
  if (chatId === state.activeChatId) return;
  saveChatUI();
  state.activeChatId = chatId;
  loadChatUI();
}

async function closeChat(chatId) {
  if (state.chats.length <= 1) return;
  const wasActive = chatId === state.activeChatId;
  state.chats = state.chats.filter((chat) => chat.id !== chatId);
  try { await api("/api/chat/close", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ chat_id: chatId }) }); } catch {}
  if (wasActive) state.activeChatId = state.chats[0].id;
  loadChatUI();
}

function newChat() {
  saveChatUI();
  const max = state.status.max_live_chats || 8;
  if (state.chats.length >= max) {
    alert(state.language === "mm" ? `တစ်ချိန်တည်းတွင် ချတ် ${max} ခုအထိသာ ဖွင့်နိုင်ပါသည်။` : `You can keep up to ${max} chats live at once.`);
    return;
  }
  const chat = createChat(state.chats.length + 1);
  chat.web.limit = state.status.web_search_limit || 4;
  state.chats.push(chat);
  state.activeChatId = chat.id;
  loadChatUI();
}

$("newChatButton").addEventListener("click", newChat);

function setProfileFromAuth(auth = {}) {
  state.profile = {
    chatbotId: auth.chatbot_id || state.profile.chatbotId || "",
    displayName: auth.display_name || state.profile.displayName || "",
    emailPresent: Boolean(auth.email_present),
    phonePresent: Boolean(auth.phone_present),
    contactVerified: Boolean(auth.contact_verified),
  };
  updateProfileUI();
}

function updateProfileUI() {
  if ($("settingsChatbotId")) $("settingsChatbotId").textContent = state.profile.chatbotId || "—";
  if ($("settingsProfileText")) {
    const contacts = [state.profile.emailPresent ? "email saved" : "no email", state.profile.phonePresent ? "phone saved" : "no phone"].join(" · ");
    $("settingsProfileText").textContent = state.profile.chatbotId
      ? `${state.profile.displayName || "Local user"} · ${contacts} · contacts are not ownership-verified offline.`
      : "Signed in with a device-bound Chatbot ID.";
  }
}

async function initialise() {
  try {
    const device = await api("/api/device");
    state.deviceId = device.device_id;
    $("detectedDeviceId").textContent = device.device_id;
    const bindingMessage = device.binding_ok
      ? (device.binding_status === "enrolled" ? "This copy is now securely bound to this device." : "Device verified. This copy is bound to this computer.")
      : "Device mismatch: this copy belongs to another computer or its binding was changed.";
    if ($("deviceBindingStatus")) {
      $("deviceBindingStatus").textContent = bindingMessage;
      $("deviceBindingStatus").classList.toggle("binding-error", !device.binding_ok);
    }
    if (!device.binding_ok) {
      $("loginButton").disabled = true;
      $("showRegistrationButton").disabled = true;
      $("loginError").textContent = bindingMessage;
    }
    applyLanguage(state.language);
    const auth = await api("/api/auth/me");
    if (auth.authenticated) { setProfileFromAuth(auth); await showApp(); }
    else { $("loginScreen").classList.remove("hidden"); $("appShell").classList.add("hidden"); }
  } catch (error) { $("loginError").textContent = error.message; }
}

async function showApp() {
  try {
    const auth = await api("/api/auth/me");
    if (auth.authenticated) setProfileFromAuth(auth);
  } catch { /* The active session may already be represented in local state. */ }
  $("loginScreen").classList.add("hidden");
  $("appShell").classList.remove("hidden");
  $("languageSelect").value = state.language;
  $("encodingSelect").value = state.inputEncoding;
  updateTopics(activeChat().topic);
  await Promise.all([loadStatus(), refreshStorage(), loadPeriodicTable()]);
  renderPractice();
  drawGraph();
  loadChatUI();
  applyLanguage(state.language);
  updateProfileUI();
}

$("copyDeviceId").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(state.deviceId);
    $("copyDeviceId").textContent = "Copied";
    setTimeout(() => { $("copyDeviceId").textContent = "Copy"; }, 1200);
  } catch { /* Clipboard access may be unavailable; the ID remains visible. */ }
});

$("loginForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("loginError").textContent = "";
  $("loginButton").disabled = true;
  $("loginButton").textContent = state.language === "mm" ? "ဝင်ရောက်နေသည်…" : "Signing in…";
  try {
    const result = await api("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ chatbot_id: $("chatbotIdInput").value, pin: $("pinInput").value }) });
    state.profile.chatbotId = result.chatbot_id || "";
    state.profile.displayName = result.display_name || "";
    await showApp();
  } catch (error) { $("loginError").textContent = error.message; }
  finally {
    $("loginButton").disabled = false;
    $("loginButton").textContent = state.language === "mm" ? "ဝင်ရောက်ရန်" : "Sign in";
  }
});

$("showRegistrationButton").addEventListener("click", () => {
  $("loginForm").classList.add("hidden");
  $("registrationForm").classList.remove("hidden");
  $("registrationResult").classList.add("hidden");
  $("registrationError").textContent = "";
});

$("cancelRegistrationButton").addEventListener("click", () => {
  $("registrationForm").classList.add("hidden");
  $("loginForm").classList.remove("hidden");
  $("registrationError").textContent = "";
});

$("registrationForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("registrationError").textContent = "";
  $("registerButton").disabled = true;
  $("registerButton").textContent = state.language === "mm" ? "ဖန်တီးနေသည်…" : "Creating…";
  try {
    const result = await api("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        display_name: $("displayNameInput").value,
        pin: $("newPinInput").value,
        email: $("emailInput").value,
        phone: $("phoneInput").value,
      }),
    });
    state.profile.chatbotId = result.chatbot_id || "";
    state.profile.displayName = result.display_name || "";
    $("newChatbotId").textContent = result.chatbot_id;
    $("newRecoveryCode").textContent = result.recovery_code;
    $("registrationForm").classList.add("hidden");
    $("registrationResult").classList.remove("hidden");
  } catch (error) { $("registrationError").textContent = error.message; }
  finally {
    $("registerButton").disabled = false;
    $("registerButton").textContent = state.language === "mm" ? "Chatbot ID ဖန်တီးရန်" : "Create Chatbot ID";
  }
});

$("copyAccountDetails").addEventListener("click", async () => {
  const text = `Chatbot ID: ${$("newChatbotId").textContent}\nRecovery code: ${$("newRecoveryCode").textContent}`;
  try {
    await navigator.clipboard.writeText(text);
    $("copyAccountDetails").textContent = "Copied";
    setTimeout(() => { $("copyAccountDetails").textContent = "Copy ID and recovery code"; }, 1200);
  } catch { /* Details remain visible for manual copying. */ }
});

$("continueAfterRegistration").addEventListener("click", () => showApp());

$("recoveryForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("recoveryError").textContent = "";
  $("recoverButton").disabled = true;
  try {
    const result = await api("/api/auth/recover", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        chatbot_id: $("recoveryChatbotId").value,
        recovery_code: $("recoveryCodeInput").value,
        new_pin: $("recoveryNewPin").value,
      }),
    });
    state.profile.chatbotId = result.chatbot_id || "";
    state.profile.displayName = result.display_name || "";
    await showApp();
  } catch (error) { $("recoveryError").textContent = error.message; }
  finally { $("recoverButton").disabled = false; }
});

if ($("copyChatbotId")) $("copyChatbotId").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(state.profile.chatbotId || "");
    $("copyChatbotId").textContent = "Copied";
    setTimeout(() => { $("copyChatbotId").textContent = "Copy Chatbot ID"; }, 1200);
  } catch { /* The ID remains visible. */ }
});

$("logoutButton").addEventListener("click", async () => {
  try { await api("/api/auth/logout", { method: "POST", body: "{}" }); } catch {}
  location.reload();
});

$("languageSelect").addEventListener("change", (event) => applyLanguage(event.target.value));
if ($("loginLanguageSelect")) $("loginLanguageSelect").addEventListener("change", (event) => applyLanguage(event.target.value));
$("encodingSelect").addEventListener("change", (event) => {
  state.inputEncoding = event.target.value;
  localStorage.setItem("tutor_chatbot_input_encoding", state.inputEncoding);
});

async function loadStatus() {
  try {
    const data = await api("/api/status");
    state.status = data;
    state.chats.forEach((chat) => { chat.web.limit = data.web_search_limit || 4; });
    $("localStatus").textContent = data.local_solver ? (state.language === "mm" ? "အဆင်သင့်" : "Ready") : (state.language === "mm" ? "ထည့်သွင်းရန်လို" : "Needs install");
    $("webStatus").textContent = data.free_web_search ? (state.language === "mm" ? "ခွင့်ပြုမှ သုံးမည်" : "Permission only") : "Offline only";
    if (data.storage) updateStorageUI(data.storage);
    renderChatTabs();
    updateWebUI();
  } catch (error) { if (/sign in/i.test(error.message)) location.reload(); }
}

function updateStorageUI(storage) {
  state.storage = storage;
  const used = Number(storage.used_bytes || 0);
  const max = Number(storage.max_bytes || 1536 * 1024 * 1024);
  const warningBytes = Number(storage.warning_bytes || 600 * 1024 * 1024);
  const warningActive = Boolean(storage.warning_active ?? (used > warningBytes));
  const percent = Math.min(100, (used / max) * 100);
  $("storageMiniText").textContent = `${formatBytes(used)} / ${formatBytes(max)}`;
  $("storageMiniBar").style.width = `${percent}%`;
  $("storageLargeText").textContent = `${formatBytes(used)} used of ${formatBytes(max)}`;
  $("storageLargeBar").style.width = `${percent}%`;
  if ($("settingsStorageText")) {
    $("settingsStorageText").textContent = `${formatBytes(used)} used of ${formatBytes(max)}. A cleanup reminder appears after ${formatBytes(warningBytes)}.`;
  }
  if ($("settingsStorageBar")) $("settingsStorageBar").style.width = `${percent}%`;

  const warning = $("storageWarningBanner");
  if (warning) {
    warning.classList.toggle("hidden", !warningActive || state.storageWarningDismissed);
    warning.classList.toggle("critical", percent >= 90);
    if ($("storageWarningText")) {
      $("storageWarningText").textContent = `${formatBytes(used)} is stored locally, above the ${formatBytes(warningBytes)} reminder level. Open Settings and delete unused PDFs or files.`;
    }
  }
  renderSelectedFiles();
}

async function refreshStorage() {
  try { const storage = await api("/api/storage"); updateStorageUI(storage); renderFileLibrary(); }
  catch (error) { $("uploadError").textContent = error.message; }
}

function pdfMaxFiles() {
  return Number(state.storage.batch_max_files || state.status.storage?.batch_max_files || 3);
}

function pdfMaxBytes() {
  return Number(state.storage.batch_max_bytes || state.status.storage?.batch_max_bytes || 25 * 1024 * 1024);
}

function selectedBytes(ids = activeChat().selectedFileIds) {
  return ids.reduce((sum, id) => {
    const file = state.storage.files.find((item) => item.id === id);
    return sum + (file?.size || 0);
  }, 0);
}

function validateSelection(ids) {
  const unique = [...new Set(ids)];
  if (unique.length > pdfMaxFiles()) return `Select no more than ${pdfMaxFiles()} PDFs for this chat.`;
  if (selectedBytes(unique) > pdfMaxBytes()) return `Selected PDFs must not exceed ${formatBytes(pdfMaxBytes())} combined.`;
  return "";
}

function selectedFiles() {
  return activeChat().selectedFileIds.map((id) => state.storage.files.find((file) => file.id === id)).filter(Boolean);
}

function renderSelectedFiles() {
  const chat = activeChat();
  chat.selectedFileIds = chat.selectedFileIds.filter((id) => state.storage.files.some((file) => file.id === id));
  $("selectedFiles").replaceChildren();
  selectedFiles().forEach((file) => {
    const chip = document.createElement("div");
    chip.className = "file-chip";
    const name = document.createElement("span");
    name.textContent = `${file.original_name} · ${formatBytes(file.size)}`;
    const remove = document.createElement("button");
    remove.type = "button"; remove.textContent = "×"; remove.title = "Remove from this chat";
    remove.addEventListener("click", () => { chat.selectedFileIds = chat.selectedFileIds.filter((id) => id !== file.id); renderSelectedFiles(); renderFileLibrary(); });
    chip.append(name, remove); $("selectedFiles").appendChild(chip);
  });
  if ($("pdfSelectionStatus")) {
    $("pdfSelectionStatus").textContent = `${chat.selectedFileIds.length} of ${pdfMaxFiles()} PDFs selected · ${formatBytes(selectedBytes())} of ${formatBytes(pdfMaxBytes())}`;
  }
}

async function uploadFiles(fileList) {
  const files = Array.from(fileList || []);
  $("uploadError").textContent = "";
  if (!files.length) return;
  if (files.length > pdfMaxFiles()) { $("uploadError").textContent = `Choose no more than ${pdfMaxFiles()} PDFs at once.`; return; }
  if (files.some((file) => file.type !== "application/pdf" && !file.name.toLowerCase().endsWith(".pdf"))) { $("uploadError").textContent = "Only PDF files are allowed."; return; }
  const total = files.reduce((sum, file) => sum + file.size, 0);
  if (total > pdfMaxBytes()) { $("uploadError").textContent = `The combined PDFs must not exceed ${formatBytes(pdfMaxBytes())}.`; return; }
  const form = new FormData();
  files.forEach((file) => form.append("files", file, file.name));
  $("pdfDropZone").classList.add("dragging");
  try {
    const data = await api("/api/storage/upload", { method: "POST", body: form });
    state.storageWarningDismissed = false;
    updateStorageUI(data.storage);
    const newIds = data.uploaded.map((file) => file.id);
    const combinedIds = [...new Set([...activeChat().selectedFileIds, ...newIds])];
    const selectionError = validateSelection(combinedIds);
    if (selectionError) {
      activeChat().selectedFileIds = newIds;
      $("uploadError").textContent = "PDFs uploaded. The new batch replaced the previous chat selection to stay within 3 PDFs / 25 MB.";
    } else {
      activeChat().selectedFileIds = combinedIds;
    }
    renderSelectedFiles(); renderFileLibrary();
  } catch (error) { $("uploadError").textContent = error.message; }
  finally { $("pdfDropZone").classList.remove("dragging"); $("pdfInput").value = ""; }
}

$("pdfDropZone").addEventListener("click", () => $("pdfInput").click());
$("pdfDropZone").addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); $("pdfInput").click(); } });
$("pdfInput").addEventListener("change", (event) => uploadFiles(event.target.files));
$("libraryUploadButton").addEventListener("click", () => $("pdfInput").click());
["dragenter", "dragover"].forEach((type) => $("pdfDropZone").addEventListener(type, (event) => { event.preventDefault(); $("pdfDropZone").classList.add("dragging"); }));
["dragleave", "drop"].forEach((type) => $("pdfDropZone").addEventListener(type, (event) => { event.preventDefault(); $("pdfDropZone").classList.remove("dragging"); }));
$("pdfDropZone").addEventListener("drop", (event) => {
  if (event.dataTransfer.files.length) uploadFiles(event.dataTransfer.files);
  else { const text = event.dataTransfer.getData("text/plain"); if (text) $("questionInput").value += `${$("questionInput").value ? "\n" : ""}${text}`; }
});

function renderFileLibrary() {
  const library = $("fileLibrary");
  library.replaceChildren();
  if (!state.storage.files.length) {
    const empty = document.createElement("article"); empty.className = "card empty-card"; empty.textContent = "No PDFs stored yet. Add up to three PDFs at a time."; library.appendChild(empty); return;
  }
  state.storage.files.forEach((file) => {
    const card = document.createElement("article"); card.className = "card file-card";
    const header = document.createElement("div"); header.className = "file-card-header";
    const icon = document.createElement("div"); icon.className = "file-card-icon"; icon.textContent = "PDF";
    const deleteButton = document.createElement("button"); deleteButton.className = "delete-file"; deleteButton.textContent = "Delete"; deleteButton.addEventListener("click", () => deleteFile(file.id, file.original_name));
    header.append(icon, deleteButton);
    const title = document.createElement("h4"); title.textContent = file.original_name; title.title = file.original_name;
    const details = document.createElement("p"); const date = new Date(file.uploaded_at); details.textContent = `${formatBytes(file.size)} · ${Number.isNaN(date.getTime()) ? "Stored locally" : date.toLocaleString()}`;
    const useButton = document.createElement("button"); useButton.className = "secondary-btn";
    const isSelected = activeChat().selectedFileIds.includes(file.id); useButton.textContent = isSelected ? "Selected for tutor" : "Use in tutor"; useButton.disabled = isSelected;
    useButton.addEventListener("click", () => {
      const nextIds = [...activeChat().selectedFileIds.filter((id) => id !== file.id), file.id];
      const selectionError = validateSelection(nextIds);
      if (selectionError) { $("uploadError").textContent = selectionError; switchView("tutor"); return; }
      activeChat().selectedFileIds = nextIds;
      $("uploadError").textContent = "";
      renderSelectedFiles(); renderFileLibrary(); switchView("tutor");
    });
    card.append(header, title, details, useButton); library.appendChild(card);
  });
}

async function deleteFile(id, name) {
  if (!confirm(`Delete "${name}" from local storage?`)) return;
  try {
    const data = await api(`/api/storage?id=${encodeURIComponent(id)}`, { method: "DELETE" });
    state.chats.forEach((chat) => { chat.selectedFileIds = chat.selectedFileIds.filter((fileId) => fileId !== id); });
    updateStorageUI(data.storage); renderFileLibrary();
  } catch (error) { alert(error.message); }
}

$("openFolderButton").addEventListener("click", async () => { try { await api("/api/storage/open", { method: "POST", body: "{}" }); } catch (error) { alert(error.message); } });

if ($("storageWarningSettings")) $("storageWarningSettings").addEventListener("click", () => {
  state.storageWarningDismissed = false;
  switchView("about");
  $("storageWarningBanner")?.classList.add("hidden");
  $("settingsManageFiles")?.focus();
});
if ($("storageWarningDismiss")) $("storageWarningDismiss").addEventListener("click", () => {
  state.storageWarningDismissed = true;
  $("storageWarningBanner")?.classList.add("hidden");
});
if ($("settingsManageFiles")) $("settingsManageFiles").addEventListener("click", () => switchView("files"));
if ($("settingsOpenFolder")) $("settingsOpenFolder").addEventListener("click", async () => {
  try { await api("/api/storage/open", { method: "POST", body: "{}" }); }
  catch (error) { alert(error.message); }
});

function appendTextWithLinks(container, text) {
  const urlPattern = /(https?:\/\/[^\s]+)/g;
  String(text).split(urlPattern).forEach((part) => {
    if (/^https?:\/\//.test(part)) { const link = document.createElement("a"); link.href = part; link.target = "_blank"; link.rel = "noopener noreferrer"; link.textContent = part; container.appendChild(link); }
    else container.appendChild(document.createTextNode(part));
  });
}

function createMessageElement(role, text, meta = "") {
  const message = document.createElement("div"); message.className = `chat-message ${role}`;
  const bubble = document.createElement("div"); bubble.className = "chat-bubble"; appendTextWithLinks(bubble, text);
  const metadata = document.createElement("div"); metadata.className = "chat-meta"; metadata.textContent = meta || (role === "user" ? (state.language === "mm" ? "သင်" : "You") : "Tutor");
  message.append(bubble, metadata); return message;
}

function welcomeHTML() {
  return state.language === "mm"
    ? `<div class="welcome-state"><div class="welcome-icon">ƒ</div><h4>မေးခွန်းမေးနိုင်ပါပြီ။</h4><p>သင်္ချာ၊ ရူပဗေဒနှင့် A Level ဓာတုဗေဒမေးခွန်းများ၊ ဓာတုညီမျှခြင်းနှင့် PDF များကို စက်တွင်း၌ အသုံးပြုနိုင်ပါသည်။</p></div>`
    : `<div class="welcome-state"><div class="welcome-icon">ƒ</div><h4>Ready when you are.</h4><p>Type a question or attach a PDF. The tutor can solve maths, physics, chemistry and biology problems, balance equations, define variables and check the answer.</p></div>`;
}

function renderChatLog() {
  if (!$("chatLog")) return;
  $("chatLog").replaceChildren();
  const messages = activeChat().messages;
  if (!messages.length) $("chatLog").innerHTML = welcomeHTML();
  else messages.forEach((item) => $("chatLog").appendChild(createMessageElement(item.role, item.text, item.meta)));
  $("chatLog").scrollTop = $("chatLog").scrollHeight;
  $("answerSource").textContent = messages.length ? (messages.at(-1).meta || "Tutor") : languageText[state.language].ready;
}

function addMessage(role, text, meta = "") {
  const item = { role, text: String(text), meta };
  activeChat().messages.push(item);
  const welcome = $("chatLog").querySelector(".welcome-state"); if (welcome) welcome.remove();
  const element = createMessageElement(role, text, meta); $("chatLog").appendChild(element); $("chatLog").scrollTop = $("chatLog").scrollHeight; return element;
}

function addLoadingMessage() {
  const welcome = $("chatLog").querySelector(".welcome-state"); if (welcome) welcome.remove();
  const message = document.createElement("div"); message.className = "chat-message assistant loading-message";
  message.innerHTML = `<div class="chat-bubble"><div class="loading-row"><div class="spinner"></div><span>${state.language === "mm" ? "အဆင့်လိုက်တွက်ချက်နေသည်…" : "Working through the question carefully…"}</span></div></div><div class="chat-meta">Tutor</div>`;
  $("chatLog").appendChild(message); $("chatLog").scrollTop = $("chatLog").scrollHeight; return message;
}

function updateWebUI(used = activeChat().web.used, limit = activeChat().web.limit) {
  const web = activeChat().web;
  web.used = Number.isFinite(Number(used)) ? Number(used) : web.used;
  web.limit = Number.isFinite(Number(limit)) ? Number(limit) : web.limit;
  const remaining = Math.max(0, web.limit - web.used);
  $("webSearchRemaining").textContent = `${remaining} of ${web.limit} left`;
  $("webSearchNext").disabled = !web.permission || remaining <= 0;
  if (remaining <= 0) $("webSearchNext").checked = false;
  $("webStatus").textContent = web.permission ? `${remaining} ${state.language === "mm" ? "ကြိမ်ကျန်" : "left"}` : (state.language === "mm" ? "ခွင့်ပြုမှ သုံးမည်" : "Permission only");
}

$("webPermission").addEventListener("change", (event) => {
  if (event.target.checked) {
    const message = state.language === "mm"
      ? "ဤချတ်အတွက် အခမဲ့ဝဘ်ရှာဖွေမှုကို ခွင့်ပြုမလား?\n\nမေးခွန်းသည် 'နောက်မေးခွန်းအတွက် ရှာဖွေမှု ၁ ကြိမ်သုံးရန်' ကိုလည်း ရွေးထားမှသာ အခမဲ့ရှာဖွေရေးပံ့ပိုးသူများသို့ ပို့မည်။ ချတ်တစ်ခုလျှင် အများဆုံး ၄ ကြိမ်။ သင်္ချာ၊ ရူပဗေဒ၊ ဓာတုဗေဒနှင့် ဇီဝဗေဒရလဒ်များကိုသာ စက်တွင်းတွက်စက်သို့ ပို့မည်။"
      : "Allow live web search for this chat?\n\nOnly questions where ‘Use 1 search for the next question’ is also checked will be sent to the configured free search providers. Maximum: 4 searches in this chat. Maths, physics, chemistry and biology snippets go to local calculators; unrelated results stay for manual review.";
    if (!confirm(message)) event.target.checked = false;
  }
  activeChat().web.permission = event.target.checked;
  if (!activeChat().web.permission) $("webSearchNext").checked = false;
  updateWebUI();
});

async function askTutor() {
  const question = $("questionInput").value.trim();
  if (!question) { $("uploadError").textContent = state.language === "mm" ? "မေးခွန်းတစ်ခု ရိုက်ထည့်ပါ။" : "Enter a question first."; $("questionInput").focus(); return; }
  $("uploadError").textContent = "";
  const chat = activeChat();
  const selected = selectedFiles();
  const fileText = selected.length ? `\n\nAttached: ${selected.map((file) => file.original_name).join(", ")}` : "";
  addMessage("user", question + fileText, state.language === "mm" ? "သင်" : "You");
  const previousHistory = chat.history.slice(-8);
  chat.history.push({ role: "user", text: question });
  chat.draft = "";
  const loading = addLoadingMessage();
  $("askTutorButton").disabled = true;
  $("answerSource").textContent = languageText[state.language].working;
  const useWeb = chat.web.permission && $("webSearchNext").checked;
  try {
    const data = await api("/api/tutor", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, subject: $("subjectSelect").value, level: $("levelSelect").value, topic: $("topicSelect").value, file_ids: chat.selectedFileIds, history: previousHistory, chat_id: chat.web.chatId, web_permission: chat.web.permission, use_web: useWeb, language: state.language, input_encoding: state.inputEncoding }),
    });
    loading.remove();
    addMessage("assistant", data.answer, data.source || "Tutor");
    chat.history.push({ role: "assistant", text: data.answer });
    $("answerSource").textContent = data.source || "Tutor";
    if (Number.isFinite(Number(data.web_searches_used))) updateWebUI(Number(data.web_searches_used), Number(data.web_search_limit || 4));
    $("webSearchNext").checked = false;
    $("questionInput").value = "";
    if (chat.messages.length === 2) chat.title = question.replace(/\s+/g, " ").slice(0, 22) || chat.title;
    renderChatTabs();
  } catch (error) {
    loading.remove();
    addMessage("assistant", `${state.language === "mm" ? "မေးခွန်းကို မဖြေနိုင်ခဲ့ပါ။" : "I could not answer that question."}\n\n${error.message}`, "Connection issue");
    $("answerSource").textContent = "Error";
  } finally { $("askTutorButton").disabled = false; }
}

$("askTutorButton").addEventListener("click", askTutor);
$("questionInput").addEventListener("input", () => { activeChat().draft = $("questionInput").value; });
$("questionInput").addEventListener("keydown", (event) => { if ((event.ctrlKey || event.metaKey) && event.key === "Enter") askTutor(); });
$("clearQuestionButton").addEventListener("click", () => { $("questionInput").value = ""; activeChat().draft = ""; $("uploadError").textContent = ""; });

document.querySelectorAll(".example-chip").forEach((button) => button.addEventListener("click", () => {
  $("subjectSelect").value = button.dataset.subject; updateTopics(); $("questionInput").value = button.dataset.example; activeChat().draft = button.dataset.example; $("questionInput").focus();
}));

// ---------------- Per-chat study timer ----------------
function currentElapsed(chat = activeChat()) { return chat.timer.elapsedMs + (chat.timer.startedAt ? Date.now() - chat.timer.startedAt : 0); }
function formatDuration(milliseconds) {
  const totalSeconds = Math.max(0, Math.floor(milliseconds / 1000));
  const hours = Math.floor(totalSeconds / 3600); const minutes = Math.floor((totalSeconds % 3600) / 60); const seconds = totalSeconds % 60;
  return [hours, minutes, seconds].map((value) => String(value).padStart(2, "0")).join(":");
}
function updateTimerUI() {
  const timer = activeChat().timer;
  $("timerDisplay").textContent = formatDuration(currentElapsed());
  $("timerStart").disabled = Boolean(timer.startedAt); $("timerStop").disabled = !timer.startedAt;
}
function startTimer() { const timer = activeChat().timer; if (timer.startedAt) return; timer.startedAt = Date.now(); updateTimerUI(); }
function stopTimer() { const timer = activeChat().timer; if (!timer.startedAt) return; timer.elapsedMs += Date.now() - timer.startedAt; timer.startedAt = 0; updateTimerUI(); }
function resetTimer() { const timer = activeChat().timer; timer.elapsedMs = 0; timer.startedAt = 0; updateTimerUI(); }
$("timerStart").addEventListener("click", startTimer); $("timerStop").addEventListener("click", stopTimer); $("timerReset").addEventListener("click", resetTimer);
setInterval(updateTimerUI, 250);

// ---------------- Periodic table ----------------
const categoryLabels = {
  "alkali-metal": "Alkali metal", "alkaline-earth": "Alkaline-earth metal",
  transition: "Transition metal", "post-transition": "Post-transition metal",
  metalloid: "Metalloid", nonmetal: "Non-metal", halogen: "Halogen",
  "noble-gas": "Noble gas", lanthanide: "Lanthanide", actinide: "Actinide",
};

async function loadPeriodicTable() {
  try {
    const response = await fetch("periodic_table.json", { cache: "no-store" });
    if (!response.ok) throw new Error("Periodic table data could not be loaded.");
    state.elements = await response.json();
    renderPeriodicTable();
  } catch (error) {
    $("elementDetails").innerHTML = `<p class="error-text">${error.message}</p>`;
  }
}

function showElement(element) {
  const mass = Number(element.atomic_mass).toLocaleString(undefined, { maximumFractionDigits: 4 });
  $("elementDetails").innerHTML = `
    <p class="eyebrow">Element details</p>
    <div class="element-hero" data-category="${element.category}">
      <span>${element.atomic_number}</span><strong>${element.symbol}</strong><small>${element.name}</small>
    </div>
    <dl class="element-facts">
      <div><dt>Relative atomic mass</dt><dd>${mass}</dd></div>
      <div><dt>Group</dt><dd>${element.group ?? "f-block"}</dd></div>
      <div><dt>Period</dt><dd>${element.period}</dd></div>
      <div><dt>Classification</dt><dd>${categoryLabels[element.category] || element.category}</dd></div>
      <div><dt>Electron configuration</dt><dd>${element.electron_configuration}</dd></div>
      <div><dt>Oxidation guidance</dt><dd>${element.oxidation_hint}</dd></div>
    </dl>
    <button id="askAboutElement" class="primary-btn full-width">Ask the chemistry tutor</button>`;
  $("askAboutElement").addEventListener("click", () => {
    $("subjectSelect").value = "Chemistry";
    updateTopics();
    $("questionInput").value = `Explain the A Level chemistry of ${element.name} (${element.symbol}), including its electron configuration, likely oxidation states and periodic trends.`;
    switchView("tutor");
    $("questionInput").focus();
  });
}

function renderPeriodicTable() {
  if (!state.elements.length || !$("periodicTable")) return;
  const query = ($("elementSearch")?.value || "").trim().toLowerCase();
  $("periodicTable").replaceChildren();
  state.elements.forEach((element) => {
    const matches = !query || element.name.toLowerCase().includes(query) || element.symbol.toLowerCase() === query || String(element.atomic_number) === query;
    const tile = document.createElement("button");
    tile.type = "button";
    tile.className = `element-tile ${matches ? "" : "dimmed"}`;
    tile.dataset.category = element.category;
    tile.style.gridColumn = String(element.display_column);
    tile.style.gridRow = String(element.display_row);
    tile.title = `${element.atomic_number}. ${element.name}`;
    tile.innerHTML = `<span>${element.atomic_number}</span><strong>${element.symbol}</strong><small>${element.name}</small>`;
    tile.addEventListener("click", () => showElement(element));
    $("periodicTable").appendChild(tile);
  });
}

$("elementSearch").addEventListener("input", renderPeriodicTable);

// ---------------- Practice ----------------
async function renderPractice(filter = $("practiceFilter").value || "all") {
  const grid = $("practiceGrid");
  grid.replaceChildren();
  const loading = document.createElement("article");
  loading.className = "card practice-item";
  loading.innerHTML = "<h4>Loading offline practice...</h4><p>The local study database is selecting a fresh set of questions.</p>";
  grid.appendChild(loading);

  let items = [];
  try {
    const data = await api(`/api/study/practice?filter=${encodeURIComponent(filter)}&limit=12`);
    items = Array.isArray(data.items) ? data.items : [];
  } catch (_error) {
    items = practiceQuestions.filter((item) => filter === "all" || item.categories.includes(filter));
  }
  if (!items.length) items = practiceQuestions;

  grid.replaceChildren();
  items.forEach((item) => {
    const card = document.createElement("article");
    card.className = "card practice-item";
    const tag = document.createElement("span");
    tag.className = "tag";
    tag.textContent = item.tag || `${item.level || ""} ${item.subject || ""}`.trim();
    const title = document.createElement("h4");
    title.textContent = item.title;
    const question = document.createElement("p");
    question.textContent = item.question;
    const button = document.createElement("button");
    button.className = "show-solution";
    button.textContent = "Show gentle solution";
    const solution = document.createElement("div");
    solution.className = "solution";
    solution.textContent = item.solution;
    button.addEventListener("click", () => {
      const open = solution.classList.toggle("open");
      button.textContent = open ? "Hide solution" : "Show gentle solution";
    });
    card.append(tag, title, question, button, solution);
    grid.appendChild(card);
  });
}

$("practiceFilter").addEventListener("change", () => { void renderPractice(); });

// ---------------- Graph lab ----------------
const canvas = $("graphCanvas");
const ctx = canvas.getContext("2d");
const graphBounds = { xmin: -10, xmax: 10, ymin: -10, ymax: 10 };

function prepareExpression(raw) {
  let expression = raw.trim().toLowerCase();
  if (!expression) throw new Error("Please enter a function.");
  if (!/^[0-9x+\-*/^()., a-z]+$/.test(expression)) throw new Error("The function contains unsupported characters.");
  const allowedWords = ["x", "sin", "cos", "tan", "sqrt", "abs", "exp", "log", "ln", "pi", "e"];
  const words = expression.match(/[a-z]+/g) || [];
  words.forEach((word) => {
    if (!allowedWords.includes(word)) throw new Error(`Unsupported function: ${word}`);
  });
  expression = expression.replace(/\s+/g, "");
  expression = expression.replace(/(\d|x|\))(?=x|\()/g, "$1*");
  expression = expression.replace(/x(?=\d)/g, "x*");
  expression = expression.replace(/\)(?=\d|x)/g, ")*");
  expression = expression.replace(/\^/g, "**");
  expression = expression.replace(/\bln\b/g, "log");
  expression = expression.replace(/\bpi\b/g, "Math.PI");
  expression = expression.replace(/\be\b/g, "Math.E");
  ["sin", "cos", "tan", "sqrt", "abs", "exp", "log"].forEach((name) => {
    expression = expression.replace(new RegExp(`\\b${name}\\b`, "g"), `Math.${name}`);
  });
  return expression;
}

function compileFunction(raw) {
  const expression = prepareExpression(raw);
  const fn = new Function("x", `"use strict"; return (${expression});`);
  [-1, 0, 1].forEach((value) => {
    const result = fn(value);
    if (typeof result !== "number") throw new Error("The expression did not return a number.");
  });
  return fn;
}

function derivative(fn, x) {
  const h = Math.max(1e-5, Math.abs(x) * 1e-5);
  return (fn(x + h) - fn(x - h)) / (2 * h);
}

function integrate(fn, a, b, n = 1200) {
  if (a === b) return 0;
  const sign = a < b ? 1 : -1;
  const left = Math.min(a, b);
  const right = Math.max(a, b);
  const h = (right - left) / n;
  let sum = 0.5 * (fn(left) + fn(right));
  for (let index = 1; index < n; index += 1) sum += fn(left + index * h);
  return sign * sum * h;
}

function xToPx(x) { return (x - graphBounds.xmin) / (graphBounds.xmax - graphBounds.xmin) * canvas.width; }
function yToPx(y) { return canvas.height - (y - graphBounds.ymin) / (graphBounds.ymax - graphBounds.ymin) * canvas.height; }

function drawGrid() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.lineWidth = 1;
  ctx.font = "12px system-ui";
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (let x = Math.ceil(graphBounds.xmin); x <= graphBounds.xmax; x += 1) {
    const px = xToPx(x);
    ctx.strokeStyle = x === 0 ? "#879a95" : "#edf2f0";
    ctx.beginPath(); ctx.moveTo(px, 0); ctx.lineTo(px, canvas.height); ctx.stroke();
    if (x !== 0 && x % 2 === 0) { ctx.fillStyle = "#81918d"; ctx.fillText(String(x), px, yToPx(0) + 7); }
  }
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let y = Math.ceil(graphBounds.ymin); y <= graphBounds.ymax; y += 1) {
    const py = yToPx(y);
    ctx.strokeStyle = y === 0 ? "#879a95" : "#edf2f0";
    ctx.beginPath(); ctx.moveTo(0, py); ctx.lineTo(canvas.width, py); ctx.stroke();
    if (y !== 0 && y % 2 === 0) { ctx.fillStyle = "#81918d"; ctx.fillText(String(y), xToPx(0) - 7, py); }
  }
}

function drawCurve(fn, strokeStyle, lineWidth = 3) {
  ctx.strokeStyle = strokeStyle;
  ctx.lineWidth = lineWidth;
  ctx.beginPath();
  let drawing = false;
  for (let px = 0; px <= canvas.width; px += 1) {
    const x = graphBounds.xmin + (px / canvas.width) * (graphBounds.xmax - graphBounds.xmin);
    const y = fn(x);
    if (!Number.isFinite(y) || Math.abs(y) > 1e5) {
      drawing = false;
      continue;
    }
    const py = yToPx(y);
    if (!drawing) { ctx.moveTo(px, py); drawing = true; } else { ctx.lineTo(px, py); }
  }
  ctx.stroke();
}

function shadeArea(fn, a, b) {
  const left = Math.max(graphBounds.xmin, Math.min(a, b));
  const right = Math.min(graphBounds.xmax, Math.max(a, b));
  if (left >= right) return;
  ctx.beginPath();
  ctx.moveTo(xToPx(left), yToPx(0));
  const samples = 400;
  for (let index = 0; index <= samples; index += 1) {
    const x = left + (index / samples) * (right - left);
    const y = fn(x);
    if (Number.isFinite(y)) ctx.lineTo(xToPx(x), yToPx(y));
  }
  ctx.lineTo(xToPx(right), yToPx(0));
  ctx.closePath();
  ctx.fillStyle = "rgba(47, 125, 108, .14)";
  ctx.fill();
}

function formatNumber(value) {
  if (!Number.isFinite(value)) return "undefined";
  if (Math.abs(value) >= 10000 || (Math.abs(value) > 0 && Math.abs(value) < 0.001)) return value.toExponential(3);
  return Number(value.toFixed(4)).toString();
}

function drawGraph() {
  if (!canvas || !ctx) return;
  $("graphError").textContent = "";
  $("x0Value").textContent = Number($("x0Slider").value).toFixed(1);
  try {
    const fn = compileFunction($("functionInput").value);
    const x0 = Number($("x0Slider").value);
    const a = Number($("areaA").value);
    const b = Number($("areaB").value);
    drawGrid();
    if ($("showArea").checked) shadeArea(fn, a, b);
    drawCurve(fn, "#2f7d6c", 3.2);
    if ($("showDerivative").checked) drawCurve((x) => derivative(fn, x), "#765fb1", 2.2);
    if ($("showTangent").checked) {
      const y0 = fn(x0);
      const slope = derivative(fn, x0);
      drawCurve((x) => y0 + slope * (x - x0), "#d47d4b", 2.2);
      ctx.fillStyle = "#d47d4b";
      ctx.beginPath();
      ctx.arc(xToPx(x0), yToPx(y0), 6, 0, Math.PI * 2);
      ctx.fill();
    }
    $("fx0Metric").textContent = formatNumber(fn(x0));
    $("slopeMetric").textContent = formatNumber(derivative(fn, x0));
    $("areaMetric").textContent = formatNumber(integrate(fn, a, b));
  } catch (error) {
    drawGrid();
    $("graphError").textContent = error.message;
    $("fx0Metric").textContent = "—";
    $("slopeMetric").textContent = "—";
    $("areaMetric").textContent = "—";
  }
}

$("drawGraph").addEventListener("click", drawGraph);
$("x0Slider").addEventListener("input", drawGraph);
["functionInput", "areaA", "areaB", "showDerivative", "showTangent", "showArea"].forEach((id) => {
  $(id).addEventListener("change", drawGraph);
});


if ($("saveAppName")) $("saveAppName").addEventListener("click", () => {
  const name = cleanAppName($("appNameInput").value);
  if (name.length < 2) {
    $("appNameStatus").textContent = state.language === "mm" ? "အမည်ကို အနည်းဆုံး စာလုံး ၂ လုံး ရိုက်ပါ။" : "Use at least 2 characters.";
    return;
  }
  applyAppName(name, true);
  $("appNameStatus").textContent = state.language === "mm" ? `အက်ပ်အမည်ကို “${name}” ဟု သိမ်းပြီးပါပြီ။` : `App name saved as “${name}”.`;
});
if ($("resetAppName")) $("resetAppName").addEventListener("click", () => {
  localStorage.removeItem("tutor_chatbot_app_name");
  applyAppName("tutor Chatbot", false);
  $("appNameStatus").textContent = state.language === "mm" ? "မူလအမည် tutor Chatbot သို့ ပြန်ထားပြီးပါပြီ။" : "Restored the default name: tutor Chatbot.";
});

applyAppName(state.appName);
updateWebUI();
initialise();
