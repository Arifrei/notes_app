/**
 * Alpine.js Global State Store
 * Centralized state management for the notes app
 */
document.addEventListener('alpine:init', () => {
    Alpine.store('app', {
        // State
        currentNoteId: null,
        notes: [],
        isLoading: false,
        searchQuery: '',
        filters: { type: 'all' },
        editorReady: false,

        // Actions
        async loadNotes() {
            this.isLoading = true;
            try {
                const params = {};
                if (this.filters.type !== 'all') {
                    params.type = this.filters.type;
                }

                let data;
                if (this.searchQuery) {
                    data = await API.search.query(this.searchQuery, {
                        type: this.filters.type !== 'all' ? this.filters.type : null
                    });
                    this.notes = data.results || [];
                } else {
                    data = await API.notes.getAll(params);
                    this.notes = data.notes || [];
                }
            } catch (error) {
                console.error('Failed to load notes:', error);
                Toast.error('Failed to load notes');
            } finally {
                this.isLoading = false;
            }
        },

        async selectNote(id) {
            this.currentNoteId = id;
            await Editor.loadNote(id);
        },

        setFilter(type) {
            this.filters.type = type;
            this.loadNotes();
        },

        setSearchQuery(query) {
            this.searchQuery = query;
            this.loadNotes();
        },

        clearSelection() {
            this.currentNoteId = null;
        }
    });
});
