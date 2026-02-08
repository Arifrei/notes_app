/**
 * Version History Feature
 * Displays version history and allows restoring previous versions
 */
const VersionsFeature = {
    MAX_DIFF_SIZE: 10000,  // 10KB threshold for truncation

    async show(noteId) {
        try {
            const data = await API.versions.getAll(noteId);
            const versions = data.versions || [];

            if (versions.length === 0) {
                Toast.info('No version history available');
                return;
            }

            Modal.create({
                title: 'Version History',
                size: 'large',
                content: this.renderVersionsList(versions, noteId),
                actions: [
                    { label: 'Close', className: 'btn-secondary', handler: () => Modal.close() }
                ]
            });
        } catch (error) {
            ErrorHandler.handle(error, 'VersionsFeature.show');
        }
    },

    renderVersionsList(versions, noteId) {
        return `
            <div class="versions-list">
                ${versions.map(v => `
                    <div class="version-item">
                        <div class="version-header">
                            <span class="version-number">Version ${v.version_number}</span>
                            <span class="version-date">${new Date(v.created_at).toLocaleString()}</span>
                        </div>
                        <p class="version-type">${this.formatChangeType(v.change_type)}: ${v.change_description || 'No description'}</p>
                        <div class="version-actions">
                            <button class="btn btn-secondary btn-sm" onclick="VersionsFeature.showDiff(${noteId}, ${v.version_number})">
                                View Changes
                            </button>
                            <button class="btn btn-primary btn-sm" onclick="VersionsFeature.restore(${noteId}, ${v.version_number})">
                                Restore
                            </button>
                        </div>
                    </div>
                `).join('')}
            </div>
        `;
    },

    formatChangeType(type) {
        const types = {
            'user_edit': 'User Edit',
            'ai_cleanup': 'AI Cleanup',
            'summary_regen': 'Summary Regenerated',
            'restore': 'Restored',
            'merge': 'Merged'
        };
        return types[type] || type;
    },

    async showDiff(noteId, versionNumber) {
        try {
            // Get current note and the version
            const [noteData, versionData] = await Promise.all([
                API.notes.get(noteId),
                API.versions.getAll(noteId)
            ]);

            const currentNote = noteData.note;
            const version = versionData.versions.find(v => v.version_number === versionNumber);

            if (!version) {
                Toast.error('Version not found');
                return;
            }

            const oldText = version.content || '';
            const newText = currentNote.display_text || currentNote.raw_text || '';

            // Truncate if too large
            const isTruncated = oldText.length > this.MAX_DIFF_SIZE || newText.length > this.MAX_DIFF_SIZE;
            const diffHtml = this.generateDiffHtml(
                isTruncated ? oldText.slice(0, this.MAX_DIFF_SIZE) : oldText,
                isTruncated ? newText.slice(0, this.MAX_DIFF_SIZE) : newText
            );

            Modal.create({
                title: `Changes since Version ${versionNumber}`,
                size: 'large',
                content: `
                    ${isTruncated ? '<p class="warning">Note truncated for performance. Showing first 10KB.</p>' : ''}
                    <div class="diff-view">${diffHtml}</div>
                `,
                actions: [
                    { label: 'Close', className: 'btn-secondary', handler: () => Modal.close() }
                ]
            });
        } catch (error) {
            ErrorHandler.handle(error, 'VersionsFeature.showDiff');
        }
    },

    generateDiffHtml(oldText, newText) {
        // Use jsdiff library if available
        if (typeof Diff !== 'undefined') {
            const diff = Diff.diffLines(oldText, newText);
            return diff.map(part => {
                const className = part.added ? 'diff-added' : part.removed ? 'diff-removed' : 'diff-unchanged';
                return `<div class="${className}">${this.escapeHtml(part.value)}</div>`;
            }).join('');
        }

        // Fallback: just show the old text
        return `<pre>${this.escapeHtml(oldText)}</pre>`;
    },

    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    },

    async restore(noteId, versionNumber) {
        if (!confirm('Restore to this version? Current changes will be saved as a new version.')) {
            return;
        }

        try {
            await API.versions.restore(noteId, versionNumber);
            Toast.success('Version restored');
            Modal.close();
            Editor.loadNote(noteId);
            NotesList.refresh();
        } catch (error) {
            ErrorHandler.handle(error, 'VersionsFeature.restore');
        }
    }
};

window.VersionsFeature = VersionsFeature;
