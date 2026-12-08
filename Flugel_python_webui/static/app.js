const messages = document.querySelector("#messages");
const welcomeBlock = document.querySelector("#welcome-block");
const chatForm = document.querySelector("#chat-form");
const messageInput = document.querySelector("#message-input");
const sendButton = document.querySelector("#send-button");
const composerStatus = document.querySelector("#composer-status");
const audioFileButton = document.querySelector("#audio-file-button");
const audioFileInput = document.querySelector("#audio-file-input");
const serviceList = document.querySelector("#service-list");
const serviceCount = document.querySelector("#service-count");
const appsPreview = document.querySelector("#app-preview-list");
const appsGrid = document.querySelector("#apps-grid");
const appsCount = document.querySelector("#apps-count");
const appFilter = document.querySelector("#app-filter");
const appsFeedback = document.querySelector("#apps-feedback");
const previewFeedback = document.querySelector("#preview-feedback");
const voiceToggle = document.querySelector("#voice-toggle");
const micButton = document.querySelector("#mic-button");
const systemLabel = document.querySelector("#system-label");
const systemLight = document.querySelector("#system-light");
const sidebarStatusDot = document.querySelector("#sidebar-status-dot");
const sidebarStatusLabel = document.querySelector("#sidebar-status-label");
const pageTitle = document.querySelector("#page-title");
const newChatButton = document.querySelector("#new-chat");
const documentsCanvas = document.querySelector("#documents-canvas");
const documentsMap = document.querySelector("#documents-map");
const documentsCount = document.querySelector("#documents-count");
const documentsWorkspace = document.querySelector("#documents-workspace");
const documentsEmpty = document.querySelector("#documents-empty");
const documentTooltip = document.querySelector("#document-tooltip");
const documentName = document.querySelector("#document-name");
const documentPath = document.querySelector("#document-path");
const documentMetadata = document.querySelector("#document-metadata");
const documentPreview = document.querySelector("#document-preview");
const CHAT_STORAGE_KEY = "flugel.activeChat.v1";

const serviceNames = {
  router: "Маршрутизатор",
  executor: "Запуск приложений",
  llm: "LLM",
  logs_cache: "LLM + кэш",
  files_internet: "Файлы и интернет",
};

let voiceEnabled = false;
let recognition = null;
let apps = [];
let documentPoints = [];
let documentPositions = [];
let conversationId = createConversationId();
let conversationTitle = "Новый чат";
let conversationMessages = [];

try {
  const savedConversation = JSON.parse(localStorage.getItem(CHAT_STORAGE_KEY) || "null");
  if (savedConversation && Array.isArray(savedConversation.messages)) {
    conversationId = savedConversation.sessionId || conversationId;
    conversationTitle = savedConversation.title || conversationTitle;
    conversationMessages = savedConversation.messages.filter((message) =>
      message && ["user", "assistant"].includes(message.role) && typeof message.content === "string",
    );
  }
} catch {
  localStorage.removeItem(CHAT_STORAGE_KEY);
}

function createConversationId() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  return `chat-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function saveConversation() {
  try {
    localStorage.setItem(CHAT_STORAGE_KEY, JSON.stringify({
      sessionId: conversationId,
      title: conversationTitle,
      messages: conversationMessages,
    }));
  } catch {
    composerStatus.textContent = "Не удалось сохранить локальный контекст";
  }
}

function setView(viewName) {
  const isApplications = viewName === "applications";
  const isDocuments = viewName === "documents";
  document.querySelectorAll(".view").forEach((view) => {
    const active = view.id === `view-${viewName}`;
    view.classList.toggle("is-visible", active);
    view.hidden = !active;
  });
  document.querySelectorAll(".nav-button[data-view]").forEach((button) => {
    const active = button.dataset.view === viewName;
    button.classList.toggle("is-active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  pageTitle.textContent = isApplications
    ? "Приложения"
    : isDocuments
      ? "База документов"
      : "Диалог";
  if (isDocuments) window.requestAnimationFrame(loadDocuments);
}

function makeMessage(role, text, label, audioUrl = null) {
  const article = document.createElement("article");
  article.className = `message message--${role}`;
  if (label) {
    const heading = document.createElement("span");
    heading.className = "message-label";
    heading.textContent = label;
    article.append(heading);
  }
  const content = document.createElement("span");
  content.textContent = text;
  article.append(content);
  if (audioUrl) {
    const audioLink = document.createElement("a");
    audioLink.className = "message-download";
    audioLink.href = audioUrl;
    audioLink.download = "flugel-answer.mp3";
    audioLink.textContent = "Скачать MP3-озвучку";
    article.append(audioLink);
  }
  return article;
}

function makeLoadingMessage() {
  const bubble = document.createElement("div");
  bubble.className = "message message--loading";
  bubble.setAttribute("aria-label", "Flugel отвечает");
  for (let index = 0; index < 3; index += 1) {
    const dot = document.createElement("span");
    dot.className = "loading-dot";
    bubble.append(dot);
  }
  return bubble;
}

function scrollMessagesToEnd() {
  messages.scrollTop = messages.scrollHeight;
}

function renderConversation() {
  messages.replaceChildren();
  if (!conversationMessages.length) {
    welcomeBlock.hidden = false;
    messages.append(welcomeBlock);
    return;
  }

  welcomeBlock.hidden = true;
  for (const message of conversationMessages) {
    messages.append(makeMessage(message.role, message.content, message.role === "user" ? "ВЫ" : "FLUGEL"));
  }
  scrollMessagesToEnd();
}

async function submitMessage(text, options = {}) {
  const message = text.trim();
  if (!message || sendButton.disabled) return;

  welcomeBlock.hidden = true;
  messages.append(makeMessage("user", message, options.userLabel || "ВЫ"));
  const loading = makeLoadingMessage();
  messages.append(loading);
  scrollMessagesToEnd();
  sendButton.disabled = true;
  composerStatus.textContent = "Flugel формирует ответ";

  const pendingMessages = [...conversationMessages, { role: "user", content: message }];
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        messages: pendingMessages.slice(-40),
        audio_response: options.audioResponse === true,
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Не удалось получить ответ");

    loading.remove();
    messages.append(makeMessage("assistant", data.reply, "FLUGEL", data.audio_url));
    if (data.audio_error) {
      composerStatus.textContent = data.audio_error;
    }
    conversationMessages = [...pendingMessages, { role: "assistant", content: data.reply }];
    if (conversationMessages.length === 2) conversationTitle = message.slice(0, 120);
    saveConversation();
    if (voiceEnabled) speak(data.reply);
  } catch (error) {
    loading.remove();
    messages.append(makeMessage("error", error.message || "Сервис недоступен", "ОШИБКА"));
  } finally {
    sendButton.disabled = false;
    composerStatus.textContent = "Готов принимать запросы";
    messageInput.value = "";
    resizeInput();
    messageInput.focus();
    scrollMessagesToEnd();
  }
}

async function submitAudioFile(file) {
  if (!file || sendButton.disabled) return;
  if (!file.name.toLowerCase().endsWith(".mp3")) {
    composerStatus.textContent = "Поддерживаются только MP3-файлы";
    audioFileInput.value = "";
    return;
  }

  sendButton.disabled = true;
  audioFileButton.disabled = true;
  composerStatus.textContent = "Распознаю речь в MP3";
  const formData = new FormData();
  formData.append("file", file);

  try {
    const response = await fetch("/api/transcribe", { method: "POST", body: formData });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Не удалось распознать речь");
    if (!data.text || !data.text.trim()) throw new Error("В MP3 не распознана речь");

    sendButton.disabled = false;
    composerStatus.textContent = "Распознано; отправляю запрос";
    await submitMessage(data.text, {
      audioResponse: true,
      userLabel: `АУДИО · ${file.name}`,
    });
  } catch (error) {
    sendButton.disabled = false;
    welcomeBlock.hidden = true;
    messages.append(makeMessage("error", error.message || "Ошибка обработки MP3", "ОШИБКА"));
    scrollMessagesToEnd();
    composerStatus.textContent = "Готов принимать запросы";
  } finally {
    audioFileButton.disabled = false;
    audioFileInput.value = "";
  }
}

async function startNewChat() {
  if (sendButton.disabled || newChatButton.disabled) return;
  if (!conversationMessages.length) {
    resetConversation();
    return;
  }

  newChatButton.disabled = true;
  composerStatus.textContent = "Архивирую предыдущий чат";
  try {
    const response = await fetch("/api/chats/archive", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: conversationId,
        title: conversationTitle,
        messages: conversationMessages,
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Не удалось сохранить предыдущий чат");

    resetConversation();
    composerStatus.textContent = data.vector_db_saved
      ? "Предыдущий чат сохранён в кэш и память"
      : "Чат сохранён в кэш; vector DB недоступна";
  } catch (error) {
    composerStatus.textContent = error.message || "Архивирование не удалось; чат оставлен открытым";
  } finally {
    newChatButton.disabled = false;
  }
}

function resetConversation() {
  conversationId = createConversationId();
  conversationTitle = "Новый чат";
  conversationMessages = [];
  localStorage.removeItem(CHAT_STORAGE_KEY);
  renderConversation();
  messageInput.value = "";
  resizeInput();
  messageInput.focus();
}

function resizeInput() {
  messageInput.style.height = "auto";
  messageInput.style.height = `${Math.min(messageInput.scrollHeight, 150)}px`;
}

function setStatus(element, online) {
  element.classList.toggle("is-online", online);
  element.classList.toggle("is-offline", !online);
}

function renderServices(statuses) {
  const entries = Object.entries(serviceNames);
  serviceList.replaceChildren();
  let onlineCount = 0;
  for (const [service, label] of entries) {
    const online = Boolean(statuses[service]);
    if (online) onlineCount += 1;
    const row = document.createElement("li");
    row.className = "service-row";
    const name = document.createElement("span");
    const dot = document.createElement("i");
    dot.className = `service-dot${online ? " is-online" : " is-offline"}`;
    const text = document.createElement("span");
    text.textContent = label;
    name.append(dot, text);
    const state = document.createElement("span");
    state.className = `service-state${online ? " is-online" : " is-offline"}`;
    state.textContent = online ? "онлайн" : "нет связи";
    row.append(name, state);
    serviceList.append(row);
  }

  serviceCount.textContent = `${onlineCount} / ${entries.length}`;
  const allOnline = onlineCount === entries.length;
  systemLabel.textContent = allOnline ? "Все системы онлайн" : `${onlineCount} из ${entries.length} сервисов`;
  setStatus(systemLight, onlineCount > 0);
  setStatus(sidebarStatusDot, onlineCount > 0);
  sidebarStatusLabel.textContent = onlineCount > 0 ? "Сервисы доступны" : "Нет связи с сервисами";
}

async function refreshHealth() {
  try {
    const response = await fetch("/api/health", { cache: "no-store" });
    if (!response.ok) throw new Error("health request failed");
    const data = await response.json();
    renderServices(data.services || {});
  } catch {
    renderServices({});
  }
}

function appInitial(name) {
  return [...name.trim()][0]?.toLocaleUpperCase("ru-RU") || "?";
}

function makeAppRow(application, compact = false) {
  const row = document.createElement("div");
  row.className = compact ? "app-row" : "app-card";
  const identity = document.createElement("div");
  identity.className = "app-name-wrap";
  const monogram = document.createElement("span");
  monogram.className = "app-monogram";
  monogram.textContent = appInitial(application.name);
  const name = document.createElement("span");
  name.className = "app-name";
  name.textContent = application.name;
  identity.append(monogram, name);
  if (application.source === "PATH") {
    const source = document.createElement("span");
    source.className = "app-source";
    source.textContent = "PATH";
    identity.append(source);
  }

  const button = document.createElement("button");
  button.className = "launch-button";
  button.type = "button";
  button.textContent = "Запустить";
  button.addEventListener("click", () => launchApp(application.name, button));
  row.append(identity, button);
  return row;
}

function renderApps() {
  appsPreview.replaceChildren();
  appsGrid.replaceChildren();
  appsCount.textContent = `${apps.length} приложений`;

  if (!apps.length) {
    const empty = document.createElement("p");
    empty.className = "muted-copy";
    empty.textContent = "Нет разрешённых приложений";
    appsPreview.append(empty.cloneNode(true));
    appsGrid.append(empty);
    return;
  }

  for (const application of apps.slice(0, 5)) {
    appsPreview.append(makeAppRow(application, true));
  }

  const query = appFilter.value.trim().toLocaleLowerCase("ru-RU");
  const filteredApps = query
    ? apps.filter((application) => application.name.toLocaleLowerCase("ru-RU").includes(query))
    : apps;
  appsCount.textContent = query ? `${filteredApps.length} / ${apps.length}` : `${apps.length} приложений`;
  for (const application of filteredApps) {
    appsGrid.append(makeAppRow(application));
  }
  if (!filteredApps.length) {
    const empty = document.createElement("p");
    empty.className = "muted-copy";
    empty.textContent = "Совпадений нет";
    appsGrid.append(empty);
  }
}

async function loadApps() {
  try {
    const response = await fetch("/api/apps", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Не удалось загрузить список");
    apps = data.apps || [];
    renderApps();
  } catch (error) {
    appsPreview.textContent = "Список недоступен";
    appsGrid.textContent = error.message || "Список недоступен";
    appsGrid.className = "apps-grid has-error";
  }
}

async function loadDocuments() {
  documentsCount.textContent = "Загрузка индекса…";
  try {
    const response = await fetch("/api/documents/points", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Индекс недоступен");
    documentPoints = Array.isArray(data.points) ? data.points : [];
    documentsWorkspace.textContent = data.workspace || "Файлы текущей рабочей папки";
    documentsCount.textContent = `${data.total ?? documentPoints.length} документов · ${data.used_count ?? 0} использованы в последнем запросе`;
    documentsEmpty.hidden = documentPoints.length > 0;
    drawDocumentPoints();
  } catch (error) {
    documentPoints = [];
    documentsCount.textContent = "Не удалось загрузить базу документов";
    documentsEmpty.textContent = error.message || "Индекс недоступен";
    documentsEmpty.hidden = false;
    drawDocumentPoints();
  }
}

function drawDocumentPoints() {
  const context = documentsCanvas.getContext("2d");
  if (!context) return;
  const bounds = documentsCanvas.getBoundingClientRect();
  if (!bounds.width || !bounds.height) return;

  const pixelRatio = window.devicePixelRatio || 1;
  documentsCanvas.width = Math.round(bounds.width * pixelRatio);
  documentsCanvas.height = Math.round(bounds.height * pixelRatio);
  context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
  context.clearRect(0, 0, bounds.width, bounds.height);

  const inset = 28;
  const plotWidth = Math.max(bounds.width - inset * 2, 1);
  const plotHeight = Math.max(bounds.height - inset * 2, 1);
  documentPositions = documentPoints.map((point) => ({
    point,
    x: inset + point.x * plotWidth,
    y: inset + (1 - point.y) * plotHeight,
  }));

  for (const position of documentPositions) {
    const radius = position.point.used ? 6 : 4.5;
    context.beginPath();
    context.arc(position.x, position.y, radius, 0, Math.PI * 2);
    context.fillStyle = position.point.used ? "#e15e3d" : "#5f927c";
    context.globalAlpha = position.point.used ? 1 : 0.78;
    context.fill();
    context.globalAlpha = 1;
    context.lineWidth = position.point.used ? 2 : 1;
    context.strokeStyle = "#fbfcfa";
    context.stroke();
  }
}

function formatDocumentSize(value) {
  if (!Number.isFinite(value)) return "—";
  if (value < 1024) return `${value} Б`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} КБ`;
  return `${(value / (1024 * 1024)).toFixed(1)} МБ`;
}

function showDocumentDetails(point, pointerX, pointerY) {
  const metadata = point.metadata || {};
  documentName.textContent = metadata.name || "Файл";
  documentPath.textContent = metadata.relative_path || metadata.path || "Путь не указан";
  documentMetadata.replaceChildren();

  const entries = [
    ["Размер", formatDocumentSize(metadata.size)],
    ["Изменён", metadata.mtime_ns ? new Date(metadata.mtime_ns / 1e6).toLocaleString("ru-RU") : "—"],
    ["Использование", point.used ? "Последний запрос модели" : "Не использовался"],
  ];
  for (const [label, value] of entries) {
    const row = document.createElement("div");
    row.className = "document-metadata-row";
    const term = document.createElement("dt");
    term.textContent = label;
    const description = document.createElement("dd");
    description.textContent = value;
    row.append(term, description);
    documentMetadata.append(row);
  }
  documentPreview.textContent = point.preview || "Для этого документа нет текстового превью.";

  documentTooltip.replaceChildren();
  const title = document.createElement("strong");
  title.textContent = metadata.name || "Документ";
  const path = document.createElement("span");
  path.textContent = metadata.relative_path || metadata.path || "";
  const state = document.createElement("span");
  state.textContent = point.used ? "Использован в последнем запросе" : "Не использовался в последнем запросе";
  documentTooltip.append(title, path, state);
  documentTooltip.hidden = false;

  const mapBounds = documentsMap.getBoundingClientRect();
  const tooltipX = Math.min(pointerX + 14, mapBounds.width - documentTooltip.offsetWidth - 10);
  const tooltipY = Math.min(pointerY + 14, mapBounds.height - documentTooltip.offsetHeight - 10);
  documentTooltip.style.left = `${Math.max(10, tooltipX)}px`;
  documentTooltip.style.top = `${Math.max(10, tooltipY)}px`;
}

documentsCanvas.addEventListener("pointermove", (event) => {
  const bounds = documentsCanvas.getBoundingClientRect();
  const pointerX = event.clientX - bounds.left;
  const pointerY = event.clientY - bounds.top;
  let nearest = null;
  let nearestDistance = 13 ** 2;

  for (const position of documentPositions) {
    const dx = position.x - pointerX;
    const dy = position.y - pointerY;
    const distance = dx * dx + dy * dy;
    if (distance < nearestDistance) {
      nearest = position;
      nearestDistance = distance;
    }
  }

  if (!nearest) {
    documentTooltip.hidden = true;
    documentsCanvas.style.cursor = "default";
    return;
  }
  documentsCanvas.style.cursor = "pointer";
  showDocumentDetails(nearest.point, pointerX, pointerY);
});

documentsCanvas.addEventListener("pointerleave", () => {
  documentTooltip.hidden = true;
  documentsCanvas.style.cursor = "default";
});

async function launchApp(appName, button) {
  button.disabled = true;
  setLaunchFeedback(`Запуск: ${appName}`);
  try {
    const response = await fetch("/api/execute", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ app_name: appName }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Не удалось запустить приложение");
    setLaunchFeedback(`${data.application} запущено · PID ${data.pid}`, "is-success");
  } catch (error) {
    setLaunchFeedback(error.message || "Сервис запуска недоступен", "is-error");
  } finally {
    button.disabled = false;
  }
}

function setLaunchFeedback(message, state = "") {
  for (const element of [appsFeedback, previewFeedback]) {
    element.className = `apps-feedback ${state}`;
    element.textContent = message;
  }
}

function speak(text) {
  if (!("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = "ru-RU";
  window.speechSynthesis.speak(utterance);
}

function setupSpeechRecognition() {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Recognition) {
    micButton.disabled = true;
    micButton.title = "Голосовой ввод не поддерживается этим браузером";
    return;
  }

  recognition = new Recognition();
  recognition.lang = "ru-RU";
  recognition.interimResults = false;
  recognition.maxAlternatives = 1;
  recognition.onstart = () => micButton.classList.add("is-listening");
  recognition.onend = () => micButton.classList.remove("is-listening");
  recognition.onerror = (event) => {
    micButton.classList.remove("is-listening");
    composerStatus.textContent = event.error === "not-allowed" ? "Нет доступа к микрофону" : "Голосовой ввод недоступен";
    window.setTimeout(() => { composerStatus.textContent = "Готов принимать запросы"; }, 2600);
  };
  recognition.onresult = (event) => {
    const transcript = event.results[0][0].transcript;
    messageInput.value = `${messageInput.value}${messageInput.value ? " " : ""}${transcript}`;
    resizeInput();
    messageInput.focus();
  };
}

document.querySelectorAll("[data-view]").forEach((button) => {
  button.addEventListener("click", () => setView(button.dataset.view));
});

document.querySelectorAll("[data-prompt]").forEach((button) => {
  button.addEventListener("click", () => submitMessage(button.dataset.prompt));
});

chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  submitMessage(messageInput.value);
});

messageInput.addEventListener("input", resizeInput);
messageInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    chatForm.requestSubmit();
  }
});

voiceToggle.addEventListener("click", () => {
  voiceEnabled = !voiceEnabled;
  voiceToggle.setAttribute("aria-pressed", String(voiceEnabled));
});

micButton.addEventListener("click", () => {
  if (!recognition) return;
  try {
    recognition.start();
  } catch {
    recognition.stop();
  }
});

document.querySelector("#refresh-status").addEventListener("click", refreshHealth);
document.querySelector("#refresh-documents").addEventListener("click", loadDocuments);
appFilter.addEventListener("input", renderApps);
newChatButton.addEventListener("click", startNewChat);
audioFileButton.addEventListener("click", () => audioFileInput.click());
audioFileInput.addEventListener("change", () => submitAudioFile(audioFileInput.files?.[0]));

if ("ResizeObserver" in window) {
  new ResizeObserver(drawDocumentPoints).observe(documentsMap);
} else {
  window.addEventListener("resize", drawDocumentPoints);
}

renderConversation();
setupSpeechRecognition();
loadApps();
refreshHealth();
window.setInterval(refreshHealth, 15000);