const messageInput = document.getElementById("messageInput");
const sendButton = document.getElementById("sendButton");
const chatContainer = document.getElementById("chatContainer");
const welcomeScreen = document.getElementById("welcomeScreen");

const sidebar = document.getElementById("sidebar");
const sidebarBackdrop = document.getElementById("sidebarBackdrop");
const sidebarToggle = document.getElementById("sidebarToggle");
const closeSidebarButton = document.getElementById("closeSidebarButton");

const newChatButton = document.getElementById("newChatButton");
const topbarNewChat = document.getElementById("topbarNewChat");
const historyList = document.getElementById("historyList");
const refreshHistoryButton = document.getElementById("refreshHistoryButton");

const authButtonsGroup = document.getElementById("authButtonsGroup");
const userProfileCard = document.getElementById("userProfileCard");
const userAvatar = document.getElementById("userAvatar");
const userGreeting = document.getElementById("userGreeting");
const logoutButton = document.getElementById("logoutButton");

const registerButton = document.getElementById("registerButton");
const registerModal = document.getElementById("registerModal");
const closeRegister = document.getElementById("closeRegister");
const registerForm = document.getElementById("registerForm");
const submitRegister = document.getElementById("submitRegister");
const registerMessage = document.getElementById("registerMessage");

const loginButton = document.getElementById("loginButton");
const loginModal = document.getElementById("loginModal");
const closeLogin = document.getElementById("closeLogin");
const loginForm = document.getElementById("loginForm");
const submitLogin = document.getElementById("submitLogin");
const loginMessage = document.getElementById("loginMessage");

const switchToLogin = document.getElementById("switchToLogin");
const switchToRegister = document.getElementById("switchToRegister");

let isSending = false;
let isLoggedIn = false;

// Configure Marked for clean GFM + line breaks
if (typeof marked !== "undefined" && typeof marked.setOptions === "function") {
    marked.setOptions({
        breaks: true,
        gfm: true,
    });
}

// ===============================
// SAFE MARKDOWN & MESSAGE RENDERING
// ===============================

function renderSafeMarkdown(text) {
    if (typeof marked !== "undefined" && typeof DOMPurify !== "undefined") {
        const rawHtml = marked.parse(text);
        return DOMPurify.sanitize(rawHtml);
    }
    // Safe fallback if CDN libraries fail to load
    const temp = document.createElement("div");
    temp.textContent = text;
    return temp.innerHTML.replace(/\n/g, "<br>");
}

function attachCodeCopyButtons(container) {
    const codeBlocks = container.querySelectorAll("pre");
    codeBlocks.forEach((pre) => {
        if (pre.querySelector(".code-copy-btn")) return;

        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "code-copy-btn";
        copyBtn.textContent = "Copy";

        copyBtn.addEventListener("click", async () => {
            const codeEl = pre.querySelector("code");
            const codeText = codeEl ? codeEl.textContent : pre.textContent;
            try {
                await navigator.clipboard.writeText(codeText);
                copyBtn.textContent = "Copied!";
                setTimeout(() => {
                    copyBtn.textContent = "Copy";
                }, 1500);
            } catch {
                copyBtn.textContent = "Failed";
                setTimeout(() => {
                    copyBtn.textContent = "Copy";
                }, 1500);
            }
        });

        pre.appendChild(copyBtn);
    });
}

function hideWelcomeScreen() {
    if (welcomeScreen) {
        welcomeScreen.style.display = "none";
    }
}

function showWelcomeScreen() {
    if (welcomeScreen) {
        welcomeScreen.style.display = "flex";
    }
}

function clearChatMessages() {
    const messages = chatContainer.querySelectorAll(".message");
    messages.forEach((msg) => msg.remove());
}

function scrollToBottom() {
    chatContainer.scrollTop = chatContainer.scrollHeight;
}

function addMessage(message, sender, options = {}) {
    hideWelcomeScreen();

    const messageDiv = document.createElement("div");
    messageDiv.classList.add("message");

    if (sender === "user") {
        messageDiv.classList.add("user-message");
        const messageContent = document.createElement("div");
        messageContent.classList.add("message-content");
        messageContent.textContent = message;
        messageDiv.appendChild(messageContent);
    } else {
        messageDiv.classList.add("bot-message");
        if (options.isError) {
            messageDiv.classList.add("is-error");
        }

        const avatar = document.createElement("div");
        avatar.classList.add("avatar");
        avatar.setAttribute("aria-hidden", "true");
        avatar.textContent = "🏅";

        const messageContent = document.createElement("div");
        messageContent.classList.add("message-content", "markdown-body");
        messageContent.innerHTML = renderSafeMarkdown(message);
        attachCodeCopyButtons(messageContent);

        messageDiv.appendChild(avatar);
        messageDiv.appendChild(messageContent);
    }

    chatContainer.appendChild(messageDiv);
    scrollToBottom();
    return messageDiv;
}

function createLoadingIndicator() {
    hideWelcomeScreen();

    const loadingRow = document.createElement("div");
    loadingRow.classList.add("message", "bot-message", "loading-message");
    loadingRow.setAttribute("role", "status");
    loadingRow.setAttribute("aria-label", "OLY-Chat is thinking");

    const avatar = document.createElement("div");
    avatar.classList.add("avatar");
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = "🏅";

    const bubble = document.createElement("div");
    bubble.classList.add("message-content", "loading-bubble");

    const dots = document.createElement("span");
    dots.classList.add("typing-dots");
    dots.innerHTML = "<span></span><span></span><span></span>";

    const label = document.createElement("span");
    label.classList.add("loading-label");
    label.textContent = "OLY-Chat is thinking...";

    bubble.appendChild(dots);
    bubble.appendChild(label);
    loadingRow.appendChild(avatar);
    loadingRow.appendChild(bubble);

    chatContainer.appendChild(loadingRow);
    scrollToBottom();
    return loadingRow;
}

// ===============================
// SEND CHAT MESSAGE
// ===============================

function autoResizeTextarea() {
    messageInput.style.height = "auto";
    messageInput.style.height = Math.min(messageInput.scrollHeight, 150) + "px";
}

async function sendMessage(overrideText = null) {
    if (isSending) {
        return;
    }

    const message = (
        typeof overrideText === "string" ? overrideText : messageInput.value
    ).trim();

    if (!message) {
        return;
    }

    isSending = true;
    sendButton.disabled = true;

    addMessage(message, "user");

    if (typeof overrideText !== "string") {
        messageInput.value = "";
        autoResizeTextarea();
    }

    const loadingEl = createLoadingIndicator();

    try {
        const response = await fetch("/chat", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({ message }),
        });

        let data = {};
        try {
            data = await response.json();
        } catch {
            data = {};
        }

        loadingEl.remove();

        if (!response.ok) {
            addMessage(
                data.response || "Sorry, the server returned an error. Please try again.",
                "bot",
                { isError: true }
            );
            return;
        }

        const replyText =
            data.response || "Sorry, I didn't receive a response. Please try again.";
        const looksLikeError = replyText.startsWith("❌");
        addMessage(replyText, "bot", { isError: looksLikeError });

        if (isLoggedIn) {
            loadChatHistory();
        }
    } catch (error) {
        console.error("Chat error:", error);
        loadingEl.remove();
        addMessage(
            "Unable to connect to OLY-Chat right now. Please check your connection and try again.",
            "bot",
            { isError: true }
        );
    } finally {
        isSending = false;
        sendButton.disabled = false;
        messageInput.focus();
    }
}

sendButton.addEventListener("click", () => sendMessage());

messageInput.addEventListener("input", autoResizeTextarea);

messageInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        sendMessage();
    }
});

// Suggested prompt cards on Welcome Screen
document.querySelectorAll(".prompt-card").forEach((card) => {
    card.addEventListener("click", () => {
        const prompt = card.getAttribute("data-prompt");
        if (prompt) {
            sendMessage(prompt);
        }
    });
});

// ===============================
// NEW CHAT & MOBILE SIDEBAR DRAWER
// ===============================

function openSidebar() {
    sidebar.classList.add("open");
    sidebarBackdrop.classList.add("visible");
}

function closeSidebar() {
    sidebar.classList.remove("open");
    sidebarBackdrop.classList.remove("visible");
}

if (sidebarToggle) {
    sidebarToggle.addEventListener("click", openSidebar);
}
if (closeSidebarButton) {
    closeSidebarButton.addEventListener("click", closeSidebar);
}
if (sidebarBackdrop) {
    sidebarBackdrop.addEventListener("click", closeSidebar);
}

async function startNewChat() {
    if (isSending) return;

    clearChatMessages();
    showWelcomeScreen();
    document
        .querySelectorAll(".history-item.active")
        .forEach((el) => el.classList.remove("active"));
    closeSidebar();

    try {
        await fetch("/new-chat", { method: "POST" });
    } catch (error) {
        console.error("New chat reset error:", error);
    }

    messageInput.focus();
}

if (newChatButton) {
    newChatButton.addEventListener("click", startNewChat);
}
if (topbarNewChat) {
    topbarNewChat.addEventListener("click", startNewChat);
}

// ===============================
// AUTH MODALS & VALIDATION
// ===============================

function setFeedback(el, text, type = "") {
    el.textContent = text;
    el.className = "form-feedback";
    if (type) {
        el.classList.add(`is-${type}`);
    }
}

function openModal(modal) {
    if (!modal) return;
    modal.classList.add("open");
    closeSidebar();
}

function closeModal(modal) {
    if (!modal) return;
    modal.classList.remove("open");
}

if (registerButton) {
    registerButton.addEventListener("click", () => {
        setFeedback(registerMessage, "");
        openModal(registerModal);
        document.getElementById("registerName").focus();
    });
}

if (loginButton) {
    loginButton.addEventListener("click", () => {
        setFeedback(loginMessage, "");
        openModal(loginModal);
        document.getElementById("loginEmail").focus();
    });
}

if (closeRegister) {
    closeRegister.addEventListener("click", () => closeModal(registerModal));
}
if (closeLogin) {
    closeLogin.addEventListener("click", () => closeModal(loginModal));
}

document.querySelectorAll("[data-close-modal]").forEach((backdrop) => {
    backdrop.addEventListener("click", () => {
        const targetId = backdrop.getAttribute("data-close-modal");
        closeModal(document.getElementById(targetId));
    });
});

if (switchToLogin) {
    switchToLogin.addEventListener("click", () => {
        closeModal(registerModal);
        setFeedback(loginMessage, "");
        openModal(loginModal);
    });
}

if (switchToRegister) {
    switchToRegister.addEventListener("click", () => {
        closeModal(loginModal);
        setFeedback(registerMessage, "");
        openModal(registerModal);
    });
}

document.querySelectorAll(".toggle-password").forEach((btn) => {
    btn.addEventListener("click", () => {
        const input = document.getElementById(btn.getAttribute("data-target"));
        if (!input) return;
        const isHidden = input.type === "password";
        input.type = isHidden ? "text" : "password";
        btn.textContent = isHidden ? "Hide" : "Show";
    });
});

document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
        closeModal(loginModal);
        closeModal(registerModal);
        closeSidebar();
    }
});

// Registration submit
if (registerForm) {
    registerForm.addEventListener("submit", async (event) => {
        event.preventDefault();

        const name = document.getElementById("registerName").value.trim();
        const email = document.getElementById("registerEmail").value.trim();
        const password = document.getElementById("registerPassword").value;

        if (!name || !email || !password.trim()) {
            setFeedback(registerMessage, "Please fill in all fields.", "error");
            return;
        }
        if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
            setFeedback(registerMessage, "Please enter a valid email address.", "error");
            return;
        }
        if (password.length < 4) {
            setFeedback(
                registerMessage,
                "Password must be at least 4 characters long.",
                "error"
            );
            return;
        }

        submitRegister.disabled = true;
        setFeedback(registerMessage, "Creating your account...", "info");

        try {
            const response = await fetch("/register", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ name, email, password }),
            });

            const data = await response.json();

            if (response.ok && data.success) {
                setFeedback(registerMessage, data.message, "success");
                registerForm.reset();
                setTimeout(() => {
                    closeModal(registerModal);
                    setFeedback(registerMessage, "");
                    openModal(loginModal);
                    document.getElementById("loginEmail").value = email;
                }, 1100);
            } else {
                setFeedback(
                    registerMessage,
                    data.message || "Registration failed.",
                    "error"
                );
            }
        } catch (error) {
            console.error("Registration error:", error);
            setFeedback(
                registerMessage,
                "Unable to connect. Check that Flask and MySQL are running.",
                "error"
            );
        } finally {
            submitRegister.disabled = false;
        }
    });
}

// Login submit
if (loginForm) {
    loginForm.addEventListener("submit", async (event) => {
        event.preventDefault();

        const email = document.getElementById("loginEmail").value.trim();
        const password = document.getElementById("loginPassword").value;

        if (!email || !password) {
            setFeedback(loginMessage, "Please enter your email and password.", "error");
            return;
        }

        submitLogin.disabled = true;
        setFeedback(loginMessage, "Signing in...", "info");

        try {
            const response = await fetch("/login", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ email, password }),
            });

            const data = await response.json();

            if (response.ok && data.success) {
                setFeedback(loginMessage, data.message, "success");
                await checkLoginStatus();
                setTimeout(() => {
                    closeModal(loginModal);
                    setFeedback(loginMessage, "");
                    loginForm.reset();
                }, 800);
            } else {
                setFeedback(
                    loginMessage,
                    data.message || "Invalid email or password.",
                    "error"
                );
            }
        } catch (error) {
            console.error("Login error:", error);
            setFeedback(
                loginMessage,
                "Unable to connect. Check that Flask and MySQL are running.",
                "error"
            );
        } finally {
            submitLogin.disabled = false;
        }
    });
}

// ===============================
// USER SESSION, PROFILE & LOGOUT
// ===============================

function setAuthenticatedUI(loggedIn, userName = "") {
    isLoggedIn = loggedIn;

    if (loggedIn) {
        authButtonsGroup.style.display = "none";
        userProfileCard.style.display = "flex";
        userGreeting.textContent = userName || "OLY User";
        userAvatar.textContent = (userName || "U").trim().charAt(0).toUpperCase();
        if (refreshHistoryButton) {
            refreshHistoryButton.style.display = "inline-flex";
        }
        loadChatHistory();
    } else {
        authButtonsGroup.style.display = "flex";
        userProfileCard.style.display = "none";
        if (refreshHistoryButton) {
            refreshHistoryButton.style.display = "none";
        }
        renderLoggedOutHistoryState();
    }
}

async function checkLoginStatus() {
    try {
        const response = await fetch("/session");
        const data = await response.json();
        setAuthenticatedUI(Boolean(data.logged_in), data.user_name || "");
    } catch (error) {
        console.error("Session check error:", error);
        setAuthenticatedUI(false);
    }
}

if (logoutButton) {
    logoutButton.addEventListener("click", async () => {
        try {
            const response = await fetch("/logout", { method: "POST" });
            const data = await response.json();

            if (data.success) {
                setAuthenticatedUI(false);
                clearChatMessages();
                showWelcomeScreen();
                closeSidebar();
            }
        } catch (error) {
            console.error("Logout error:", error);
        }
    });
}

// ===============================
// SIDEBAR CHAT HISTORY
// ===============================

function renderLoggedOutHistoryState() {
    historyList.innerHTML = "";
    const card = document.createElement("div");
    card.className = "history-empty-card";
    const p = document.createElement("p");
    p.textContent = "Sign in to automatically save and revisit your past conversations.";
    card.appendChild(p);
    historyList.appendChild(card);
}

function renderEmptyHistoryState() {
    historyList.innerHTML = "";
    const card = document.createElement("div");
    card.className = "history-empty-card";
    const p = document.createElement("p");
    p.textContent = "No saved conversations yet. Send a message to get started!";
    card.appendChild(p);
    historyList.appendChild(card);
}

async function loadChatHistory() {
    if (!isLoggedIn) {
        renderLoggedOutHistoryState();
        return;
    }

    try {
        const response = await fetch("/chat-history");
        if (response.status === 401) {
            renderLoggedOutHistoryState();
            return;
        }

        const data = await response.json();
        if (!response.ok || !data.success) {
            return;
        }

        historyList.innerHTML = "";

        if (!data.history || data.history.length === 0) {
            renderEmptyHistoryState();
            return;
        }

        data.history.forEach((chat) => {
            const item = document.createElement("div");
            item.className = "history-item";
            item.setAttribute("role", "button");
            item.setAttribute("tabindex", "0");

            const content = document.createElement("div");
            content.className = "history-item-content";

            const title = document.createElement("div");
            title.className = "history-item-title";
            title.textContent = chat.message;

            const preview = document.createElement("div");
            preview.className = "history-item-preview";
            preview.textContent = chat.response.replace(/\s+/g, " ").trim();

            content.appendChild(title);
            content.appendChild(preview);

            const deleteBtn = document.createElement("button");
            deleteBtn.type = "button";
            deleteBtn.className = "delete-chat-button";
            deleteBtn.title = "Delete conversation";
            deleteBtn.setAttribute("aria-label", "Delete conversation");
            deleteBtn.innerHTML =
                '<svg viewBox="0 0 24 24" width="15" height="15" stroke="currentColor" stroke-width="2" fill="none"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6M14 11v6"/></svg>';

            const openConversation = () => {
                clearChatMessages();
                addMessage(chat.message, "user");
                addMessage(chat.response, "bot");

                document
                    .querySelectorAll(".history-item.active")
                    .forEach((el) => el.classList.remove("active"));
                item.classList.add("active");
                closeSidebar();
            };

            item.addEventListener("click", openConversation);
            item.addEventListener("keydown", (event) => {
                if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    openConversation();
                }
            });

            deleteBtn.addEventListener("click", async (event) => {
                event.stopPropagation();
                if (!confirm("Delete this conversation from your history?")) {
                    return;
                }

                try {
                    const delResp = await fetch(`/delete-chat/${chat.id}`, {
                        method: "DELETE",
                    });
                    const delResult = await delResp.json();

                    if (delResp.ok && delResult.success) {
                        item.remove();
                        if (!historyList.querySelector(".history-item")) {
                            renderEmptyHistoryState();
                        }
                    } else {
                        alert(delResult.message || "Unable to delete conversation.");
                    }
                } catch (error) {
                    console.error("Delete chat error:", error);
                    alert("Something went wrong deleting this conversation.");
                }
            });

            item.appendChild(content);
            item.appendChild(deleteBtn);
            historyList.appendChild(item);
        });
    } catch (error) {
        console.error("Load chat history error:", error);
    }
}

if (refreshHistoryButton) {
    refreshHistoryButton.addEventListener("click", loadChatHistory);
}

// Initialize on load
document.addEventListener("DOMContentLoaded", () => {
    checkLoginStatus();
});
