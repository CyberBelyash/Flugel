const messages = document.querySelector("#messages");
const welcomeBlock = document.querySelector("#welcome-block");
const chatForm = document.querySelector("#chat-form");
const messageInput = document.querySelector("#message-input");
const sendButton = document.querySelector("#send-button");
const composerStatus = document.querySelector("#composer-status");
const serviceList = document.querySelector("#service-list");
const serviceCount = document.querySelector("#service-count");
const appsPreview = document.querySelector("#app-preview-list");
const appsGrid = document.querySelector("#apps-grid");
const appsCount = document.querySelector("#apps-count");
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
  pageTitle.textContent = isApplications ? "Приложения" : "Диалог";
}

function makeMessage(role, text, label) {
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

async function submitMessage(text) {
  const message = text.trim();
  if (!message || sendButton.disabled) return;

  welcomeBlock.hidden = true;
  messages.append(makeMessage("user", message, "ВЫ"));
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
      body: JSON.stringify({ messages: pendingMessages.slice(-40) }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Не удалось получить ответ");

    loading.remove();
    messages.append(makeMessage("assistant", data.reply, "FLUGEL"));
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

  for (const application of apps) {
    appsPreview.append(makeAppRow(application, true));
    appsGrid.append(makeAppRow(application));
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
newChatButton.addEventListener("click", startNewChat);

renderConversation();
setupSpeechRecognition();
loadApps();
refreshHealth();
window.setInterval(refreshHealth, 15000);