/**
 * AI Chat Component - Right Sidebar
 */
const AIChat = {
    messagesEl: null,
    inputEl: null,
    sendBtn: null,
    history: [],
    pendingDuplicate: null,
    conversationId: null,
    isLoading: false,

    init() {
        this.messagesEl = document.getElementById('chatMessages');
        this.inputEl = document.getElementById('chatInput');
        this.sendBtn = document.getElementById('sendChatBtn');
        this.conversationId = localStorage.getItem('ai_chat_conversation_id');

        // Send button
        this.sendBtn.addEventListener('click', () => this.send());

        // Enter to send (Shift+Enter for newline)
        this.inputEl.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                this.send();
            }
        });

        // Auto-resize input
        this.inputEl.addEventListener('input', () => {
            this.inputEl.style.height = 'auto';
            this.inputEl.style.height = Math.min(this.inputEl.scrollHeight, 120) + 'px';
        });

        // Toggle sidebar (close button inside sidebar)
        document.getElementById('toggleAiSidebar').addEventListener('click', () => {
            document.getElementById('aiSidebar').classList.remove('open');
        });

        // FAB to open sidebar
        const fabAiToggle = document.getElementById('fabAiToggle');
        if (fabAiToggle) {
            fabAiToggle.addEventListener('click', () => {
                document.getElementById('aiSidebar').classList.add('open');
                this.inputEl.focus();
            });
        }
    },

    /**
     * Send a message
     */
    async send() {
        const message = this.inputEl.value.trim();
        if (!message || this.isLoading) return;

        // Add user message
        this.addMessage(message, 'user');
        this.inputEl.value = '';
        this.inputEl.style.height = 'auto';

        // Show loading
        this.isLoading = true;
        this.showLoading();

        try {
            // Build context for the chat
            const context = this.buildContext();

            // Send to backend
            const response = await API.chat.send(message, context);
            this.hideLoading();

            // Handle the response based on intent
            await this.handleResponse(response);

        } catch (error) {
            this.hideLoading();
            this.addMessage('Sorry, something went wrong. Please try again.', 'ai');
            console.error(error);
        } finally {
            this.isLoading = false;
        }
    },

    /**
     * Build context for the chat request
     */
    buildContext() {
        const context = {};

        // Add current note if one is selected
        if (window.Editor && window.Editor.currentNote) {
            context.note_id = window.Editor.currentNote.id;
        }

        // Add recent message history
        const recentHistory = this.history.slice(-6).map(m => ({
            role: m.type === 'user' ? 'user' : 'assistant',
            content: m.content
        }));

        if (recentHistory.length > 0) {
            context.history = recentHistory;
        }

        if (this.pendingDuplicate) {
            context.pending_duplicate = this.pendingDuplicate;
        }

        if (this.conversationId) {
            context.conversation_id = this.conversationId;
        }

        return context;
    },

    /**
     * Handle the chat response based on action
     */
    async handleResponse(res) {
        const action = res.action;
        const message = res.response || '';
        const data = res.data || {};

        if (res.conversation_id) {
            this.conversationId = res.conversation_id;
            localStorage.setItem('ai_chat_conversation_id', this.conversationId);
        }

        // Handle note creation - refresh the list and show the new note
        if (action === 'note_created' && data.note) {
            if (data.clear_pending_duplicate) {
                this.pendingDuplicate = null;
            }
            NotesList.refresh();
            const notePreview = this.renderNotePreview(data.note);
            this.addMessage(message + notePreview, 'ai');
            return;
        }

        // Handle note update from chat feedback
        if (action === 'note_updated' && data.note) {
            if (data.clear_pending_duplicate) {
                this.pendingDuplicate = null;
            }
            NotesList.refresh();
            this.addMessage(message + this.renderNotePreview(data.note), 'ai');
            if (typeof Alpine !== 'undefined' && Alpine.store('app')) {
                Alpine.store('app').selectNote(data.note.id);
            } else {
                NotesList.selectNote(data.note.id);
            }
            return;
        }

        // Handle open existing note action from duplicate resolution
        if (action === 'open_note' && data.note) {
            if (data.clear_pending_duplicate) {
                this.pendingDuplicate = null;
            }
            this.addMessage(message + this.renderNotePreview(data.note), 'ai');
            if (typeof Alpine !== 'undefined' && Alpine.store('app')) {
                Alpine.store('app').selectNote(data.note.id);
            } else {
                NotesList.selectNote(data.note.id);
            }
            return;
        }

        // Handle search results
        if (action === 'search_results' && data.results) {
            const results = data.results;
            if (results.length === 0) {
                this.addMessage(message, 'ai');
            } else {
                const previews = results.slice(0, 5).map(n => this.renderNotePreview(n)).join('');
                const moreText = results.length > 5 ? `\n\n...and ${results.length - 5} more.` : '';
                this.addMessage(message + previews + moreText, 'ai');
            }
            return;
        }

        // Handle duplicate detection during creation
        if (action === 'duplicate_detected' && data.duplicates) {
            this.pendingDuplicate = {
                pending_content: data.pending_content || '',
                pending_type: data.pending_type || 'general',
                duplicates: data.duplicates
            };
            const duplicates = data.duplicates.high || data.duplicates.medium || [];
            const previews = duplicates.slice(0, 3).map(d => this.renderNotePreview(d.note)).join('');
            this.addMessage(message + previews, 'ai');
            return;
        }

        if (data.clear_pending_duplicate) {
            this.pendingDuplicate = null;
        }

        // Default: just show the message
        this.addMessage(message, 'ai');
    },

    /**
     * Render a note preview card (HTML)
     * Uses Alpine store if available for better state management
     */
    renderNotePreview(note) {
        const title = note.user_title || note.suggested_title || 'Untitled';
        const type = note.type === 'software_eval' ? 'Software' : note.type === 'meeting' ? 'Meeting' : 'General';

        // Use Alpine store if available, fallback to NotesList
        const clickHandler = (typeof Alpine !== 'undefined' && Alpine.store('app'))
            ? `Alpine.store('app').selectNote(${note.id})`
            : `NotesList.selectNote(${note.id})`;

        return `
            <div class="chat-note-preview" onclick="${clickHandler}">
                <div class="chat-note-preview-title">${this.escapeHtml(title)}</div>
                <div class="chat-note-preview-meta">${type}</div>
            </div>
        `;
    },

    /**
     * Add a message to the chat
     */
    addMessage(content, type) {
        const messageEl = document.createElement('div');
        messageEl.className = `chat-message ${type}`;

        const contentEl = document.createElement('div');
        contentEl.className = 'message-content';

        // Parse markdown-like formatting for AI messages
        if (type === 'ai') {
            contentEl.innerHTML = this.formatMessage(content);
        } else {
            contentEl.innerHTML = `<p>${this.escapeHtml(content)}</p>`;
        }

        messageEl.appendChild(contentEl);
        this.messagesEl.appendChild(messageEl);

        // Scroll to bottom
        this.messagesEl.scrollTop = this.messagesEl.scrollHeight;

        // Store in history
        this.history.push({ type, content });
    },

    /**
     * Format AI message content
     */
    formatMessage(content) {
        // Check if content contains HTML (like note previews)
        if (content.includes('<div class="chat-note-preview"')) {
            // Split by note previews and process text parts
            const parts = content.split(/(<div class="chat-note-preview"[\s\S]*?<\/div>)/g);
            return parts.map(part => {
                if (part.startsWith('<div class="chat-note-preview"')) {
                    return part; // Keep HTML as-is
                }
                return this.formatTextContent(part);
            }).join('');
        }

        return this.formatTextContent(content);
    },

    /**
     * Format text content with basic markdown
     */
    formatTextContent(text) {
        // Escape HTML first
        let html = this.escapeHtml(text);

        // Bold
        html = html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');

        // Lists
        html = html.replace(/^• (.+)$/gm, '<li>$1</li>');
        html = html.replace(/(<li>.*<\/li>\n?)+/g, '<ul>$&</ul>');

        // Paragraphs
        html = html.split('\n\n').map(p => `<p>${p}</p>`).join('');

        return html;
    },

    /**
     * Show loading indicator
     */
    showLoading() {
        const loadingEl = document.createElement('div');
        loadingEl.className = 'chat-loading';
        loadingEl.id = 'chatLoading';
        loadingEl.innerHTML = `
            <div class="chat-loading-dots">
                <span></span>
                <span></span>
                <span></span>
            </div>
        `;
        this.messagesEl.appendChild(loadingEl);
        this.messagesEl.scrollTop = this.messagesEl.scrollHeight;
    },

    /**
     * Hide loading indicator
     */
    hideLoading() {
        const loadingEl = document.getElementById('chatLoading');
        if (loadingEl) loadingEl.remove();
    },

    /**
     * Escape HTML
     */
    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }
};

window.AIChat = AIChat;
