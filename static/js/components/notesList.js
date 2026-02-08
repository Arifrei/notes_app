/**
 * Notes List Component - Left Sidebar
 */
const NotesList = {
    container: null,
    countEl: null,
    searchInput: null,
    filterBtns: null,
    notes: [],
    currentFilter: 'all',
    searchQuery: '',
    searchTimeout: null,

    init() {
        this.container = document.getElementById('notesList');
        this.countEl = document.getElementById('noteCount');
        this.searchInput = document.getElementById('searchInput');
        this.filterBtns = document.querySelectorAll('.filter-btn');

        // Search input
        this.searchInput.addEventListener('input', (e) => {
            this.searchQuery = e.target.value;
            clearTimeout(this.searchTimeout);
            this.searchTimeout = setTimeout(() => this.loadNotes(), 300);
        });

        // Filter buttons
        this.filterBtns.forEach(btn => {
            btn.addEventListener('click', () => {
                this.setFilter(btn.dataset.type);
            });
        });

        // New note button
        document.getElementById('newNoteBtn').addEventListener('click', () => {
            this.createNote();
        });
    },

    /**
     * Load notes from API
     */
    async loadNotes() {
        try {
            const params = {};

            if (this.currentFilter !== 'all') {
                params.type = this.currentFilter;
            }

            let data;
            if (this.searchQuery) {
                data = await API.search.query(this.searchQuery, {
                    type: this.currentFilter !== 'all' ? this.currentFilter : null
                });
                this.notes = data.results || [];
            } else {
                data = await API.notes.getAll(params);
                this.notes = data.notes || [];
            }

            // Sync with Alpine store if available
            if (typeof Alpine !== 'undefined' && Alpine.store('app')) {
                Alpine.store('app').notes = this.notes;
                Alpine.store('app').isLoading = false;
            }

            this.render();
            this.updateCount(data.total || this.notes.length);

        } catch (error) {
            Toast.error('Failed to load notes');
            console.error(error);
        }
    },

    /**
     * Render the notes list
     */
    render() {
        if (this.notes.length === 0) {
            this.container.innerHTML = `
                <div class="empty-state">
                    <p>${this.searchQuery ? 'No notes found' : 'No notes yet'}</p>
                </div>
            `;
            return;
        }

        this.container.innerHTML = this.notes.map(note => this.renderCard(note)).join('');

        // Add click handlers
        this.container.querySelectorAll('.note-card').forEach(card => {
            card.addEventListener('click', () => {
                const noteId = parseInt(card.dataset.id);
                this.selectNote(noteId);
            });
        });
    },

    /**
     * Render a single note card
     */
    renderCard(note) {
        const title = note.user_title || note.suggested_title || 'Untitled';
        const preview = this.getPreview(note.display_text || note.raw_text);
        const date = this.formatDate(note.updated_at);
        // Check both App.state and Alpine store for compatibility
        const currentId = (typeof Alpine !== 'undefined' && Alpine.store('app'))
            ? Alpine.store('app').currentNoteId
            : App.state.currentNoteId;
        const isActive = currentId === note.id;

        return `
            <div class="note-card ${isActive ? 'active' : ''}" data-id="${note.id}">
                <div class="note-card-title">${this.escapeHtml(title)}</div>
                <div class="note-card-preview">${this.escapeHtml(preview)}</div>
                <div class="note-card-meta">
                    <span class="note-card-type" data-type="${note.type}">${this.formatType(note.type)}</span>
                    <span>${date}</span>
                </div>
            </div>
        `;
    },

    /**
     * Get preview text from content (strips markdown)
     */
    getPreview(text, maxLength = 80) {
        if (!text) return '';

        // Strip markdown syntax
        let cleaned = text
            // Remove headers (# ## ### etc.)
            .replace(/^#{1,6}\s+/gm, '')
            // Remove bold/italic (**text**, *text*, __text__, _text_)
            .replace(/(\*\*|__)(.*?)\1/g, '$2')
            .replace(/(\*|_)(.*?)\1/g, '$2')
            // Remove links [text](url)
            .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
            // Remove images ![alt](url)
            .replace(/!\[([^\]]*)\]\([^)]+\)/g, '$1')
            // Remove inline code
            .replace(/`([^`]+)`/g, '$1')
            // Remove code blocks
            .replace(/```[\s\S]*?```/g, '')
            // Remove blockquotes
            .replace(/^>\s+/gm, '')
            // Remove horizontal rules
            .replace(/^[-*_]{3,}\s*$/gm, '')
            // Remove list markers
            .replace(/^[\s]*[-*+]\s+/gm, '')
            .replace(/^[\s]*\d+\.\s+/gm, '')
            // Collapse whitespace
            .replace(/\s+/g, ' ')
            .trim();

        return cleaned.length > maxLength
            ? cleaned.substring(0, maxLength) + '...'
            : cleaned;
    },

    /**
     * Format note type for display
     */
    formatType(type) {
        const types = {
            'software_eval': 'Software',
            'meeting': 'Meeting',
            'general': 'General'
        };
        return types[type] || type;
    },

    /**
     * Format date for display
     */
    formatDate(dateStr) {
        if (!dateStr) return '';
        const date = new Date(dateStr);
        const now = new Date();
        const diff = now - date;

        // Today
        if (diff < 86400000 && date.getDate() === now.getDate()) {
            return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        }

        // Yesterday
        const yesterday = new Date(now);
        yesterday.setDate(yesterday.getDate() - 1);
        if (date.getDate() === yesterday.getDate()) {
            return 'Yesterday';
        }

        // This week
        if (diff < 604800000) {
            return date.toLocaleDateString([], { weekday: 'short' });
        }

        // Older
        return date.toLocaleDateString([], { month: 'short', day: 'numeric' });
    },

    /**
     * Escape HTML to prevent XSS
     */
    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    },

    /**
     * Set current filter
     */
    setFilter(type) {
        this.currentFilter = type;

        // Update button states
        this.filterBtns.forEach(btn => {
            btn.classList.toggle('active', btn.dataset.type === type);
        });

        this.loadNotes();
    },

    /**
     * Select a note
     */
    selectNote(noteId) {
        // Update both App.state and Alpine store for compatibility
        App.state.currentNoteId = noteId;
        if (typeof Alpine !== 'undefined' && Alpine.store('app')) {
            Alpine.store('app').currentNoteId = noteId;
        }

        // Update card active state
        this.container.querySelectorAll('.note-card').forEach(card => {
            card.classList.toggle('active', parseInt(card.dataset.id) === noteId);
        });

        // Load note in editor
        Editor.loadNote(noteId);
    },

    /**
     * Update note count display
     */
    updateCount(count) {
        this.countEl.textContent = `${count} note${count !== 1 ? 's' : ''}`;
    },

    /**
     * Create a new note
     */
    async createNote() {
        try {
            const data = await API.notes.create({
                content: '# New Note\n\n',
                type: this.currentFilter !== 'all' ? this.currentFilter : 'general',
                skip_ai: true  // Skip AI processing for blank notes
            });

            Toast.success('Note created');
            await this.loadNotes();
            this.selectNote(data.note.id);

        } catch (error) {
            // Handle duplicate detection
            if (error.status === 409 && error.data?.status === 'duplicate_detected') {
                if (typeof DuplicateFeature !== 'undefined') {
                    DuplicateFeature.showCreationWarning(error.data.duplicates);
                } else {
                    Toast.warning('Potential duplicate detected');
                }
            } else {
                Toast.error('Failed to create note');
                console.error(error);
            }
        }
    },

    /**
     * Refresh the current view
     */
    refresh() {
        this.loadNotes();
    }
};

window.NotesList = NotesList;
