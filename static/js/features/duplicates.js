/**
 * Duplicates Feature
 * Handles duplicate detection and merge UI
 */
const DuplicatesFeature = {
    /**
     * Show pending duplicates panel
     */
    async showPending() {
        try {
            const response = await API.duplicates.getPending();
            const duplicates = response.duplicates || [];

            if (duplicates.length === 0) {
                Toast.show('No pending duplicates', 'info');
                return;
            }

            this.showDuplicatesPanel(duplicates);

        } catch (error) {
            console.error('Failed to fetch duplicates:', error);
            Toast.show('Failed to load duplicates', 'error');
        }
    },

    /**
     * Show the duplicates panel
     */
    showDuplicatesPanel(duplicates) {
        const content = duplicates.map(dup => `
            <div class="duplicate-item" data-id="${dup.id}">
                <div class="duplicate-header">
                    <span class="duplicate-confidence ${this.getConfidenceClass(dup.similarity_score)}">
                        ${Math.round(dup.similarity_score * 100)}% similar
                    </span>
                </div>
                <div class="duplicate-notes">
                    <div class="duplicate-note">
                        <strong>Note 1:</strong> ${this.escapeHtml(dup.note1_title || 'Untitled')}
                        <p class="text-muted">${this.truncate(dup.note1_preview || '', 100)}</p>
                    </div>
                    <div class="duplicate-note">
                        <strong>Note 2:</strong> ${this.escapeHtml(dup.note2_title || 'Untitled')}
                        <p class="text-muted">${this.truncate(dup.note2_preview || '', 100)}</p>
                    </div>
                </div>
                <div class="duplicate-actions">
                    <button class="btn btn-sm btn-secondary" onclick="DuplicatesFeature.dismiss(${dup.id})">
                        Not a Duplicate
                    </button>
                    <button class="btn btn-sm btn-primary" onclick="DuplicatesFeature.showMergeOptions(${dup.id}, ${dup.note1_id}, ${dup.note2_id})">
                        Merge
                    </button>
                </div>
            </div>
        `).join('');

        const modal = Modal.create({
            title: `Pending Duplicates (${duplicates.length})`,
            size: 'large',
            content: `<div class="duplicates-list">${content}</div>`,
            actions: [
                {
                    label: 'Close',
                    className: 'btn-secondary',
                    handler: () => modal.close()
                }
            ]
        });

        this.currentModal = modal;
    },

    /**
     * Show merge options modal
     */
    showMergeOptions(candidateId, note1Id, note2Id) {
        const modal = Modal.create({
            title: 'Merge Notes',
            content: `
                <div class="merge-options">
                    <p>Select how to merge these notes:</p>
                    <div class="merge-option-group">
                        <label class="merge-option">
                            <input type="radio" name="merge-target" value="${note1Id}" checked>
                            <span>Keep Note 1 as primary</span>
                        </label>
                        <label class="merge-option">
                            <input type="radio" name="merge-target" value="${note2Id}">
                            <span>Keep Note 2 as primary</span>
                        </label>
                    </div>
                    <div class="merge-mode-group">
                        <h4>Merge Mode:</h4>
                        <label class="merge-option">
                            <input type="radio" name="merge-mode" value="append" checked>
                            <span>Append (add content from source to target)</span>
                        </label>
                        <label class="merge-option">
                            <input type="radio" name="merge-mode" value="replace">
                            <span>Replace (use target content only)</span>
                        </label>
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
                    label: 'Merge',
                    className: 'btn-primary',
                    handler: async () => {
                        const targetId = parseInt(document.querySelector('input[name="merge-target"]:checked').value);
                        const sourceId = targetId === note1Id ? note2Id : note1Id;
                        const mergeMode = document.querySelector('input[name="merge-mode"]:checked').value;

                        modal.close();
                        await this.merge(candidateId, targetId, sourceId, mergeMode);
                    }
                }
            ]
        });
    },

    /**
     * Dismiss a duplicate candidate
     */
    async dismiss(candidateId) {
        try {
            await API.duplicates.dismiss(candidateId);
            Toast.show('Duplicate dismissed', 'success');

            // Remove from list
            const item = document.querySelector(`.duplicate-item[data-id="${candidateId}"]`);
            if (item) {
                item.remove();

                // Check if list is empty
                const remaining = document.querySelectorAll('.duplicate-item');
                if (remaining.length === 0 && this.currentModal) {
                    this.currentModal.close();
                    Toast.show('All duplicates resolved', 'success');
                }
            }

        } catch (error) {
            console.error('Failed to dismiss duplicate:', error);
            Toast.show('Failed to dismiss duplicate', 'error');
        }
    },

    /**
     * Merge two notes
     */
    async merge(candidateId, targetId, sourceId, mergeMode) {
        try {
            Toast.show('Merging notes...', 'info');
            await API.duplicates.merge(candidateId, targetId, sourceId, mergeMode);

            Toast.show('Notes merged successfully', 'success');

            // Refresh the notes list
            NotesList.refresh();

            // Close the duplicates modal
            if (this.currentModal) {
                this.currentModal.close();
            }

        } catch (error) {
            console.error('Failed to merge notes:', error);
            Toast.show('Failed to merge notes', 'error');
        }
    },

    /**
     * Handle duplicate detection during note creation
     */
    showDuplicateWarning(duplicates, content, onProceed) {
        const highDups = duplicates.high || [];
        const mediumDups = duplicates.medium || [];

        const allDups = [...highDups, ...mediumDups];
        if (allDups.length === 0) {
            onProceed();
            return;
        }

        const isBlocking = highDups.length > 0;
        const title = isBlocking ? 'Potential Duplicate Detected' : 'Similar Notes Found';
        const message = isBlocking
            ? 'This content is very similar to existing notes. Please review before creating.'
            : 'We found some similar notes. You can still create this note if needed.';

        const notesList = allDups.map(note => `
            <div class="duplicate-preview" onclick="NotesList.selectNote(${note.id})">
                <div class="duplicate-preview-title">${this.escapeHtml(note.user_title || note.suggested_title || 'Untitled')}</div>
                <div class="duplicate-preview-score">${Math.round(note.similarity * 100)}% similar</div>
                <div class="duplicate-preview-excerpt">${this.truncate(note.raw_text || '', 150)}</div>
            </div>
        `).join('');

        const modal = Modal.create({
            title: title,
            content: `
                <div class="duplicate-warning">
                    <p>${message}</p>
                    <div class="duplicate-list">
                        ${notesList}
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
                    label: isBlocking ? 'Create Anyway' : 'Create Note',
                    className: isBlocking ? 'btn-warning' : 'btn-primary',
                    handler: () => {
                        modal.close();
                        onProceed();
                    }
                }
            ]
        });
    },

    /**
     * Get confidence class for styling
     */
    getConfidenceClass(score) {
        if (score >= 0.85) return 'high';
        if (score >= 0.75) return 'medium';
        return 'low';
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
        if (text.length <= maxLength) return this.escapeHtml(text);
        return this.escapeHtml(text.substring(0, maxLength)) + '...';
    },

    /**
     * Show creation warning when duplicates are detected during note creation
     * Called from notesList.createNote() or API error handler
     */
    showCreationWarning(duplicates) {
        const allDups = duplicates.high || duplicates.medium || duplicates || [];
        if (!Array.isArray(allDups) || allDups.length === 0) {
            Toast.warning('Potential duplicate detected');
            return;
        }

        const notesList = allDups.slice(0, 3).map(dup => {
            const note = dup.note || dup;
            return `
                <div class="duplicate-preview" onclick="NotesList.selectNote(${note.id}); Modal.close();">
                    <div class="duplicate-preview-title">${this.escapeHtml(note.user_title || note.suggested_title || note.title || 'Untitled')}</div>
                    <div class="duplicate-preview-score">${Math.round((dup.similarity || dup.score || 0.5) * 100)}% similar</div>
                </div>
            `;
        }).join('');

        Modal.create({
            title: 'Similar Notes Found',
            content: `
                <div class="duplicate-warning">
                    <p>The content you're trying to create is similar to existing notes:</p>
                    <div class="duplicate-list">${notesList}</div>
                    <p class="text-muted">Click on a note to view it, or close this dialog.</p>
                </div>
            `,
            actions: [
                { label: 'Close', className: 'btn-secondary', handler: () => Modal.close() }
            ]
        });
    }
};

window.DuplicatesFeature = DuplicatesFeature;
// Alias for compatibility
window.DuplicateFeature = DuplicatesFeature;
