/**
 * AI Cleanup Feature
 * Handles AI text cleanup with diff preview
 */
const CleanupFeature = {
    currentNoteId: null,
    originalText: null,
    cleanedText: null,

    /**
     * Generate and show cleanup preview for a note
     */
    async showPreview(noteId) {
        this.currentNoteId = noteId;

        try {
            Toast.show('Generating cleanup preview...', 'info');
            const response = await API.cleanup.generate(noteId);

            this.originalText = response.original_text;
            this.cleanedText = response.cleaned_text;

            this.showDiffModal(response);

        } catch (error) {
            console.error('Cleanup generation failed:', error);
            Toast.show('Failed to generate cleanup. Please try again.', 'error');
        }
    },

    /**
     * Show the diff modal
     */
    showDiffModal(data) {
        const changes = data.changes || [];
        const changesList = changes.length > 0
            ? `<ul class="cleanup-changes">${changes.map(c => `<li>${this.escapeHtml(c)}</li>`).join('')}</ul>`
            : '<p class="text-muted">Minor formatting improvements</p>';

        const modal = Modal.create({
            title: 'AI Cleanup Preview',
            size: 'large',
            content: `
                <div class="cleanup-modal">
                    <div class="cleanup-summary">
                        <h4>Changes Made:</h4>
                        ${changesList}
                    </div>
                    <div class="cleanup-diff">
                        <div class="diff-column">
                            <h4>Original</h4>
                            <div class="diff-content original">${this.escapeHtml(this.originalText)}</div>
                        </div>
                        <div class="diff-column">
                            <h4>Cleaned</h4>
                            <div class="diff-content cleaned">${this.escapeHtml(this.cleanedText)}</div>
                        </div>
                    </div>
                </div>
            `,
            actions: [
                {
                    label: 'Cancel',
                    className: 'btn-secondary',
                    handler: () => modal.close()
                },
                {
                    label: 'Apply Cleanup',
                    className: 'btn-primary',
                    handler: async () => {
                        modal.close();
                        await this.applyCleanup();
                    }
                }
            ]
        });
    },

    /**
     * Apply the cleanup to the note
     */
    async applyCleanup() {
        if (!this.currentNoteId || !this.cleanedText) {
            Toast.show('No cleanup to apply', 'error');
            return;
        }

        try {
            Toast.show('Applying cleanup...', 'info');
            const response = await API.cleanup.apply(this.currentNoteId, this.cleanedText);

            // Refresh the editor
            if (window.Editor && window.Editor.currentNote?.id === this.currentNoteId) {
                window.Editor.loadNote(this.currentNoteId);
            }

            Toast.show('Cleanup applied successfully', 'success');

            // Reset state
            this.currentNoteId = null;
            this.originalText = null;
            this.cleanedText = null;

        } catch (error) {
            console.error('Failed to apply cleanup:', error);
            Toast.show('Failed to apply cleanup. Please try again.', 'error');
        }
    },

    /**
     * Escape HTML for safe display
     */
    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML.replace(/\n/g, '<br>');
    }
};

window.CleanupFeature = CleanupFeature;
