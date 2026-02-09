/**
 * Main Application Entry Point
 */
const App = {
    state: {
        currentNoteId: null,
        isLoading: false
    },

    /**
     * Initialize the application
     */
    async init() {
        console.log('Initializing Notes App...');

        // Initialize components
        Toast.init();
        Modal.init();
        NotesList.init();
        Editor.init();
        AIChat.init();

        // Initialize features
        SearchFeature.init();
        VoiceRecorder.init();

        // Load initial data
        await NotesList.loadNotes();

        // Initialize collections (after notes are loaded)
        if (typeof CollectionsFeature !== 'undefined') {
            await CollectionsFeature.init();
        }

        // Keyboard shortcuts
        this.setupKeyboardShortcuts();
        this.setupLockButton();

        console.log('Notes App initialized');
    },

    /**
     * Lock button for clearing session and requiring PIN again
     */
    setupLockButton() {
        const lockBtn = document.getElementById('lockBtn');
        if (!lockBtn) return;

        lockBtn.addEventListener('click', () => {
            window.location.href = '/lock';
        });
    },

    /**
     * Setup global keyboard shortcuts
     */
    setupKeyboardShortcuts() {
        document.addEventListener('keydown', (e) => {
            // Cmd/Ctrl + N: New note
            if ((e.metaKey || e.ctrlKey) && e.key === 'n') {
                e.preventDefault();
                NotesList.createNote();
            }

            // Cmd/Ctrl + F or Cmd/Ctrl + K: Focus search
            if ((e.metaKey || e.ctrlKey) && (e.key === 'f' || e.key === 'k')) {
                e.preventDefault();
                document.getElementById('searchInput').focus();
            }

            // Cmd/Ctrl + S: Save (prevent default, auto-saves)
            if ((e.metaKey || e.ctrlKey) && e.key === 's') {
                e.preventDefault();
                if (Editor.isDirty) {
                    Editor.save();
                }
            }

            // Escape: Close modal, clear search, or blur input
            if (e.key === 'Escape') {
                // First try to close modal
                if (typeof Modal !== 'undefined' && document.querySelector('.modal-overlay:not(.hidden)')) {
                    Modal.close();
                    return;
                }

                // Then try to clear search
                const searchInput = document.getElementById('searchInput');
                if (document.activeElement === searchInput && searchInput.value) {
                    searchInput.value = '';
                    NotesList.searchQuery = '';
                    NotesList.loadNotes();
                    searchInput.blur();
                    return;
                }

                // Blur any focused input
                if (document.activeElement.tagName === 'INPUT' || document.activeElement.tagName === 'TEXTAREA') {
                    document.activeElement.blur();
                }
            }

            // Arrow keys for notes list navigation (when not focused on input)
            if ((e.key === 'ArrowUp' || e.key === 'ArrowDown') &&
                !['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) {
                e.preventDefault();
                this.navigateNotesList(e.key === 'ArrowUp' ? -1 : 1);
            }
        });
    },

    /**
     * Navigate the notes list with arrow keys
     */
    navigateNotesList(direction) {
        const cards = document.querySelectorAll('.note-card');
        if (cards.length === 0) return;

        const currentId = this.state.currentNoteId ||
            (typeof Alpine !== 'undefined' && Alpine.store('app')?.currentNoteId);

        let currentIndex = -1;
        cards.forEach((card, index) => {
            if (parseInt(card.dataset.id) === currentId) {
                currentIndex = index;
            }
        });

        let newIndex = currentIndex + direction;
        if (newIndex < 0) newIndex = cards.length - 1;
        if (newIndex >= cards.length) newIndex = 0;

        const newCard = cards[newIndex];
        if (newCard) {
            NotesList.selectNote(parseInt(newCard.dataset.id));
            newCard.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        }
    }
};

// Initialize when DOM is ready
document.addEventListener('DOMContentLoaded', () => {
    App.init();
});

window.App = App;
