/**
 * Search Feature
 * Handles search functionality in the notes list
 */
const SearchFeature = {
    searchInput: null,
    searchTimeout: null,
    isSearching: false,

    /**
     * Initialize search
     */
    init() {
        this.searchInput = document.getElementById('searchInput');
        if (!this.searchInput) return;

        // Debounced search on input
        this.searchInput.addEventListener('input', () => {
            this.debounceSearch();
        });

        // Clear on escape
        this.searchInput.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') {
                this.clear();
            }
        });
    },

    /**
     * Debounce search to avoid too many requests
     */
    debounceSearch() {
        if (this.searchTimeout) {
            clearTimeout(this.searchTimeout);
        }

        this.searchTimeout = setTimeout(() => {
            this.executeSearch();
        }, 300);
    },

    /**
     * Execute the search
     */
    async executeSearch() {
        const query = this.searchInput.value.trim();

        if (!query) {
            // Reset to normal notes list
            NotesList.refresh();
            return;
        }

        if (query.length < 2) {
            return; // Don't search for single characters
        }

        this.isSearching = true;
        this.showLoading();

        try {
            const response = await API.search.query(query);
            this.displayResults(response.results || [], query);

        } catch (error) {
            console.error('Search failed:', error);
            Toast.show('Search failed', 'error');
        } finally {
            this.isSearching = false;
            this.hideLoading();
        }
    },

    /**
     * Display search results
     */
    displayResults(results, query) {
        const listEl = document.getElementById('notesList');
        if (!listEl) return;

        if (results.length === 0) {
            listEl.innerHTML = `
                <div class="notes-empty">
                    <p>No notes found for "${this.escapeHtml(query)}"</p>
                    <button class="btn btn-primary" onclick="SearchFeature.clear()">Clear Search</button>
                </div>
            `;
            return;
        }

        // Render search results with match type indicators
        listEl.innerHTML = results.map(note => {
            const title = note.user_title || note.suggested_title || 'Untitled';
            const type = this.getNoteTypeLabel(note.type);
            const matchType = this.getMatchTypeLabel(note.match_type);
            const score = note.score ? Math.round(note.score * 100) : null;

            return `
                <div class="note-card ${window.Editor?.currentNote?.id === note.id ? 'active' : ''}"
                     onclick="NotesList.selectNote(${note.id})"
                     data-note-id="${note.id}">
                    <div class="note-card-header">
                        <span class="note-type-badge ${note.type}">${type}</span>
                        ${matchType ? `<span class="match-type-badge">${matchType}</span>` : ''}
                    </div>
                    <h3 class="note-card-title">${this.highlightQuery(title, query)}</h3>
                    <p class="note-card-preview">${this.highlightQuery(this.truncate(note.raw_text || '', 100), query)}</p>
                    ${score ? `<div class="note-card-score">Relevance: ${score}%</div>` : ''}
                </div>
            `;
        }).join('');
    },

    /**
     * Clear the search
     */
    clear() {
        if (this.searchInput) {
            this.searchInput.value = '';
        }
        NotesList.refresh();
    },

    /**
     * Show loading state
     */
    showLoading() {
        const listEl = document.getElementById('notesList');
        if (listEl && !document.querySelector('.search-loading')) {
            const loader = document.createElement('div');
            loader.className = 'search-loading';
            loader.innerHTML = '<span>Searching...</span>';
            listEl.prepend(loader);
        }
    },

    /**
     * Hide loading state
     */
    hideLoading() {
        const loader = document.querySelector('.search-loading');
        if (loader) {
            loader.remove();
        }
    },

    /**
     * Get note type label
     */
    getNoteTypeLabel(type) {
        switch (type) {
            case 'software_eval': return 'Software';
            case 'meeting': return 'Meeting';
            default: return 'General';
        }
    },

    /**
     * Get match type label
     */
    getMatchTypeLabel(matchType) {
        switch (matchType) {
            case 'title': return 'Title Match';
            case 'alias': return 'Alias Match';
            case 'content': return 'Content Match';
            case 'semantic': return 'Semantic';
            default: return null;
        }
    },

    /**
     * Highlight query in text
     */
    highlightQuery(text, query) {
        const escaped = this.escapeHtml(text);
        const queryEscaped = this.escapeRegex(query);
        const regex = new RegExp(`(${queryEscaped})`, 'gi');
        return escaped.replace(regex, '<mark>$1</mark>');
    },

    /**
     * Escape regex special characters
     */
    escapeRegex(str) {
        return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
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
     * Truncate text
     */
    truncate(text, maxLength) {
        if (text.length <= maxLength) return text;
        return text.substring(0, maxLength) + '...';
    }
};

window.SearchFeature = SearchFeature;
