/**
 * Editor Component - Center Pane
 * Unified editable note with title inside content area
 */
const Editor = {
    note: null,
    saveTimeout: null,
    isDirty: false,
    editorReady: false,  // Track if Tiptap is initialized
    initTimer: null,     // Track timer for cleanup
    relatedNotesTimeout: null,  // Debounce for related notes

    // Getter for compatibility
    get currentNote() {
        return this.note;
    },

    // Content editor reference for voice feature
    get contentEditor() {
        return this.tiptapEditor;
    },

    // DOM elements
    emptyEl: null,
    contentEl: null,
    titleInput: null,
    typeBadge: null,
    verdictBadge: null,
    sectionsContainer: null,
    textEditorContainer: null,
    tiptapEditor: null,
    tiptapContainer: null,
    turndownService: null,
    verdictSelector: null,
    saveStatus: null,
    lastUpdated: null,
    editorHeader: null,

    init() {
        this.emptyEl = document.getElementById('editorEmpty');
        this.contentEl = document.getElementById('editorContent');
        this.titleInput = document.getElementById('titleInput');
        this.typeBadge = document.getElementById('typeBadge');
        this.verdictBadge = document.getElementById('verdictBadge');
        this.sectionsContainer = document.getElementById('sectionsContainer');
        this.textEditorContainer = document.getElementById('textEditorContainer');
        this.tiptapContainer = document.getElementById('tiptapEditor');
        this.verdictSelector = document.getElementById('verdictSelector');
        this.saveStatus = document.getElementById('saveStatus');
        this.lastUpdated = document.getElementById('lastUpdated');
        this.editorHeader = document.querySelector('.editor-header');

        // Title input is now readonly - title comes from H1 in content
        // Keeping reference for display purposes only

        // Initialize Turndown for HTML to Markdown conversion
        if (typeof TurndownService !== 'undefined') {
            this.turndownService = new TurndownService({
                headingStyle: 'atx',           // Use # headers
                codeBlockStyle: 'fenced',      // Use ``` code blocks
                bulletListMarker: '-',         // Use - for lists
                emDelimiter: '*',              // Use * for italics
            });
        } else {
            console.error('TurndownService not loaded');
        }

        // Initialize Tiptap WYSIWYG editor with timeout-limited retry
        const initTiptap = (attempts = 0) => {
            const MAX_ATTEMPTS = 50; // 5 seconds max (50 * 100ms)

            if (attempts >= MAX_ATTEMPTS) {
                console.error('Tiptap failed to load after 5 seconds');
                Toast.error('Editor failed to initialize. Please refresh the page.');
                this.initTimer = null;
                return;
            }

            try {
                if (typeof window.TiptapEditor !== 'undefined' && typeof window.TiptapStarterKit !== 'undefined') {
                    this.tiptapEditor = new window.TiptapEditor({
                        element: this.tiptapContainer,
                        extensions: [
                            window.TiptapStarterKit.configure({
                                heading: {
                                    levels: [1, 2, 3]  // Only allow h1, h2, h3
                                }
                            })
                        ],
                        content: '',
                        editable: true,
                        onUpdate: ({ editor }) => {
                            this.markDirty();
                            this.scheduleSave();
                            this.syncTitleFromContent();
                        }
                    });
                    this.editorReady = true;
                    this.initTimer = null;
                    console.log('Tiptap editor initialized successfully');
                } else {
                    // Tiptap not loaded yet, wait a bit and try again
                    this.initTimer = setTimeout(() => initTiptap(attempts + 1), 100);
                }
            } catch (error) {
                console.error('Failed to initialize Tiptap:', error);
                Toast.error('Editor initialization failed');
                this.initTimer = null;
            }
        };

        // Start initialization
        initTiptap();

        // Verdict buttons
        this.verdictSelector.querySelectorAll('.verdict-option').forEach(btn => {
            btn.addEventListener('click', () => {
                this.setVerdict(btn.dataset.verdict);
            });
        });

        // Delete button
        document.getElementById('deleteBtn').addEventListener('click', () => {
            this.deleteNote();
        });

        // Cleanup button
        document.getElementById('cleanupBtn').addEventListener('click', () => {
            if (this.note) {
                CleanupFeature.showPreview(this.note.id);
            } else {
                Toast.show('No note selected', 'warning');
            }
        });

        // History button
        document.getElementById('historyBtn').addEventListener('click', () => {
            if (this.note) {
                VersionsFeature.show(this.note.id);
            } else {
                Toast.warning('No note selected');
            }
        });
    },

    /**
     * Sync title from content's first line (if it's a # header)
     */
    syncTitleFromContent() {
        if (!this.tiptapEditor) return;

        // Get first node from Tiptap document
        const firstNode = this.tiptapEditor.state.doc.firstChild;

        // Check if it's an h1 heading
        if (firstNode && firstNode.type.name === 'heading' && firstNode.attrs.level === 1) {
            const title = firstNode.textContent.trim();
            if (title && this.titleInput.value !== title) {
                this.titleInput.value = title;
            }
        }
    },

    /**
     * Load a note into the editor
     */
    async loadNote(noteId) {
        try {
            // Save any pending changes first
            if (this.isDirty && this.note) {
                await this.save();
            }

            const data = await API.notes.get(noteId);
            this.note = data.note;

            this.render();
            this.showEditor();

            // Load related notes
            this.loadRelatedNotes(noteId);

        } catch (error) {
            Toast.error('Failed to load note');
            console.error(error);
        }
    },

    /**
     * Render note content in editor
     * All note types now use a unified editable textarea with title as first line
     */
    render() {
        if (!this.note) return;

        const title = this.note.user_title || this.note.suggested_title || '';

        // Title in header (kept for reference but minimized)
        this.titleInput.value = title;
        this.titleInput.placeholder = this.note.suggested_title || 'Untitled';

        // Type badge
        this.typeBadge.textContent = this.formatType(this.note.type);
        this.typeBadge.dataset.type = this.note.type;

        // Verdict badge (software notes only)
        if (this.note.type === 'software_eval' && this.note.verdict) {
            this.verdictBadge.textContent = this.formatVerdict(this.note.verdict);
            this.verdictBadge.dataset.verdict = this.note.verdict;
            this.verdictBadge.classList.remove('hidden');
        } else {
            this.verdictBadge.classList.add('hidden');
        }

        // Always use unified text editor now
        this.sectionsContainer.classList.add('hidden');
        this.textEditorContainer.classList.remove('hidden');

        // Build unified content with title as first line
        let content = '';

        // Add title as # header
        if (title) {
            content = `# ${title}\n\n`;
        }

        // Add body content
        if (this.note.type === 'software_eval' && this.note.sections && this.note.sections.length > 0) {
            // Convert sections to markdown-style headers
            content += this.sectionsToMarkdown(this.note.sections);
        } else {
            // Use display_text or raw_text
            const bodyText = this.note.display_text || this.note.raw_text || '';
            // Don't duplicate the title if it's already in the content
            if (!bodyText.startsWith('# ')) {
                content += bodyText;
            } else {
                content = bodyText;
            }
        }

        // Convert markdown to HTML and load into Tiptap
        if (this.editorReady && this.tiptapEditor) {
            const htmlContent = marked.parse(content);
            this.tiptapEditor.commands.setContent(htmlContent);
        } else {
            console.warn('Tiptap editor not ready yet');
            Toast.warning('Editor is still loading...');
        }

        // Show verdict selector for software notes
        if (this.note.type === 'software_eval') {
            this.verdictSelector.classList.remove('hidden');
            this.updateVerdictButtons();
        } else {
            this.verdictSelector.classList.add('hidden');
        }

        // Last updated
        if (this.note.updated_at) {
            this.lastUpdated.textContent = this.formatDateTime(this.note.updated_at);
        }

        this.setSaveStatus('saved');
    },

    /**
     * Convert sections array to markdown-style text
     */
    sectionsToMarkdown(sections) {
        const sectionLabels = {
            'ui_ux': 'UI/UX',
            'features': 'Features',
            'limitations': 'Limitations',
            'pricing': 'Pricing',
            'verdict': 'Verdict',
            'notes': 'Notes'
        };

        return sections.map(section => {
            const label = sectionLabels[section.section_type] || section.section_title || section.section_type;
            return `## ${label}\n${section.content}`;
        }).join('\n\n');
    },

    /**
     * Render sections for software_eval notes (legacy - kept for reference)
     * Now using unified markdown-style textarea instead
     */
    renderSections() {
        // Deprecated: sections are now rendered as markdown in the unified text editor
        // This method is kept for potential future structured view mode
    },

    /**
     * Show the editor (hide empty state)
     */
    showEditor() {
        this.emptyEl.classList.add('hidden');
        this.contentEl.classList.remove('hidden');
    },

    /**
     * Hide the editor (show empty state)
     */
    hideEditor() {
        this.emptyEl.classList.remove('hidden');
        this.contentEl.classList.add('hidden');
        this.note = null;
    },

    /**
     * Mark content as dirty (unsaved)
     */
    markDirty() {
        this.isDirty = true;
        this.setSaveStatus('saving');
    },

    /**
     * Schedule a save operation
     */
    scheduleSave() {
        clearTimeout(this.saveTimeout);
        this.saveTimeout = setTimeout(() => this.save(), 1000);
    },

    /**
     * Save the current note
     */
    async save() {
        if (!this.note || !this.isDirty) return;

        // Don't save if Tiptap isn't initialized yet
        if (!this.editorReady || !this.tiptapEditor || !this.turndownService) {
            console.warn('Editor not ready for saving');
            return;
        }

        try {
            // Get HTML from Tiptap and convert to markdown
            const htmlContent = this.tiptapEditor.getHTML();
            const fullContent = this.turndownService.turndown(htmlContent);

            // Extract title from first line if it's a # header (single source of truth)
            let title = null;  // null means "no explicit title"
            let content = fullContent;

            const lines = fullContent.split('\n');
            if (lines[0] && lines[0].startsWith('# ')) {
                const extractedTitle = lines[0].substring(2).trim();
                // Only set title if it's meaningful (not the default placeholder)
                if (extractedTitle && extractedTitle !== 'New Note') {
                    title = extractedTitle;
                }
                // Remove the title line and any following blank lines for content
                let startIndex = 1;
                while (startIndex < lines.length && lines[startIndex].trim() === '') {
                    startIndex++;
                }
                content = lines.slice(startIndex).join('\n');
            }

            // Update titleInput to reflect extracted title (display only)
            this.titleInput.value = title || 'Untitled';

            const data = {
                title: title,  // Persists to user_title in database
                content: content
            };

            await API.notes.update(this.note.id, data);

            this.isDirty = false;
            this.setSaveStatus('saved');

            // Refresh the note card in the list
            NotesList.refresh();

        } catch (error) {
            Toast.error('Failed to save');
            console.error(error);
            this.setSaveStatus('error');
        }
    },

    /**
     * Set the verdict for a software note
     */
    async setVerdict(verdict) {
        if (!this.note || this.note.type !== 'software_eval') return;

        try {
            await API.notes.setVerdict(this.note.id, verdict);

            this.note.verdict = verdict;
            this.updateVerdictButtons();

            // Update badge
            this.verdictBadge.textContent = this.formatVerdict(verdict);
            this.verdictBadge.dataset.verdict = verdict;
            this.verdictBadge.classList.remove('hidden');

            Toast.success('Verdict updated');

        } catch (error) {
            Toast.error('Failed to update verdict');
            console.error(error);
        }
    },

    /**
     * Update verdict button states
     */
    updateVerdictButtons() {
        this.verdictSelector.querySelectorAll('.verdict-option').forEach(btn => {
            btn.classList.toggle('active', btn.dataset.verdict === this.note.verdict);
        });
    },

    /**
     * Delete the current note
     */
    async deleteNote() {
        if (!this.note) return;

        Modal.confirm(
            'Are you sure you want to delete this note?',
            async () => {
                try {
                    await API.notes.delete(this.note.id);
                    Toast.success('Note deleted');
                    this.hideEditor();
                    // Update both App.state and Alpine store for compatibility
                    App.state.currentNoteId = null;
                    if (typeof Alpine !== 'undefined' && Alpine.store('app')) {
                        Alpine.store('app').currentNoteId = null;
                    }
                    NotesList.refresh();
                } catch (error) {
                    Toast.error('Failed to delete note');
                    console.error(error);
                }
            }
        );
    },

    /**
     * Set save status display
     */
    setSaveStatus(status) {
        this.saveStatus.textContent = status === 'saved' ? 'Saved' : status === 'saving' ? 'Saving...' : 'Error';
        this.saveStatus.className = `save-status ${status}`;
    },

    /**
     * Format type for display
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
     * Format verdict for display
     */
    formatVerdict(verdict) {
        const verdicts = {
            'usable': 'Usable',
            'promising': 'Promising',
            'rejected': 'Rejected',
            'needs_retest': 'Needs Retest'
        };
        return verdicts[verdict] || verdict;
    },

    /**
     * Format date/time for display
     */
    formatDateTime(dateStr) {
        const date = new Date(dateStr);
        return date.toLocaleString([], {
            month: 'short',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit'
        });
    },

    /**
     * Escape HTML
     */
    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    },

    /**
     * Load related notes for the current note with debounce
     */
    async loadRelatedNotes(noteId) {
        // Clear any pending request
        clearTimeout(this.relatedNotesTimeout);

        const container = document.getElementById('related-notes');
        if (!container) return;

        // Show loading state
        container.innerHTML = '<p class="loading">Finding related notes...</p>';

        // Debounce: wait 500ms before fetching
        this.relatedNotesTimeout = setTimeout(async () => {
            try {
                const data = await API.search.related ?
                    await fetch(`/api/search/related/${noteId}?limit=5`).then(r => r.json()) :
                    { related: [] };

                const related = (data.related || [])
                    .filter(r => r.note && r.note.id !== noteId);  // Dedupe current note

                if (related.length === 0) {
                    container.innerHTML = '<p class="empty-state-small">No related notes found</p>';
                    return;
                }

                container.innerHTML = `
                    <div class="related-notes-header" onclick="this.parentElement.classList.toggle('collapsed')">
                        <h4>Related Notes (${related.length})</h4>
                        <span class="collapse-icon">&#9660;</span>
                    </div>
                    <div class="related-notes-list">
                        ${related.map(r => `
                            <div class="related-note" onclick="NotesList.selectNote(${r.note.id})">
                                <span class="related-title">${this.escapeHtml(r.note.title || r.note.user_title || r.note.suggested_title || 'Untitled')}</span>
                                <span class="related-score">${Math.round((r.score || 0) * 100)}%</span>
                            </div>
                        `).join('')}
                    </div>
                `;
            } catch (error) {
                container.innerHTML = '<p class="empty-state-small">No related notes found</p>';
                console.error('Related notes error:', error);
            }
        }, 500);
    }
};

window.Editor = Editor;
