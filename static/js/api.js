/**
 * API Client - Handles all backend communication
 */
const API = {
    baseUrl: '/api',

    /**
     * Make a fetch request with normalized error handling
     * Errors are normalized to shape: { status, data, message }
     */
    async request(endpoint, options = {}) {
        const url = `${this.baseUrl}${endpoint}`;
        const config = {
            headers: {
                'Content-Type': 'application/json',
                ...options.headers
            },
            ...options
        };

        if (config.body && typeof config.body === 'object') {
            config.body = JSON.stringify(config.body);
        }

        try {
            const response = await fetch(url, config);
            const data = await response.json().catch(() => ({}));

            if (!response.ok) {
                // Normalize error shape for ErrorHandler
                const error = new Error(data.error || `HTTP ${response.status}`);
                error.status = response.status;
                error.data = data;
                throw error;
            }

            return data;
        } catch (error) {
            // Ensure network errors also have consistent shape
            if (!error.status) {
                error.status = 0;
                error.data = { error: 'Network error' };
            }
            console.error(`API Error [${endpoint}]:`, error);
            throw error;
        }
    },

    // Notes API
    notes: {
        /**
         * Get all notes with optional filters
         */
        async getAll(params = {}) {
            const query = new URLSearchParams(params).toString();
            const endpoint = query ? `/notes?${query}` : '/notes';
            return API.request(endpoint);
        },

        /**
         * Get a single note by ID
         */
        async get(id) {
            return API.request(`/notes/${id}`);
        },

        /**
         * Create a new note
         */
        async create(data) {
            return API.request('/notes', {
                method: 'POST',
                body: data
            });
        },

        /**
         * Update a note
         */
        async update(id, data) {
            return API.request(`/notes/${id}`, {
                method: 'PUT',
                body: data
            });
        },

        /**
         * Delete a note (soft delete)
         */
        async delete(id) {
            return API.request(`/notes/${id}`, {
                method: 'DELETE'
            });
        },

        /**
         * Restore a deleted note
         */
        async restore(id) {
            return API.request(`/notes/${id}/restore`, {
                method: 'POST'
            });
        },

        /**
         * Set verdict for a software note
         */
        async setVerdict(id, verdict, verdictNotes = null) {
            return API.request(`/notes/${id}/verdict`, {
                method: 'PUT',
                body: { verdict, verdict_notes: verdictNotes }
            });
        },

        /**
         * Get note sections
         */
        async getSections(id) {
            return API.request(`/notes/${id}/sections`);
        },

        /**
         * Get per-line classification for a software note
         */
        async getLineClassification(id) {
            return API.request(`/notes/${id}/line-classification`);
        },

        /**
         * Update a specific section
         */
        async updateSection(id, sectionType, content) {
            return API.request(`/notes/${id}/sections/${sectionType}`, {
                method: 'PUT',
                body: { content }
            });
        }
    },

    // Search API
    search: {
        /**
         * Search notes
         */
        async query(query, options = {}) {
            return API.request('/search', {
                method: 'POST',
                body: { query, ...options }
            });
        }
    },

    // Chat API
    chat: {
        /**
         * Send a message to AI chat
         */
        async send(message, context = {}) {
            return API.request('/chat', {
                method: 'POST',
                body: { message, context }
            });
        }
    },

    // Voice API
    voice: {
        /**
         * Transcribe audio file
         */
        async transcribe(audioBlob, createNote = false, noteType = 'meeting') {
            const formData = new FormData();
            formData.append('audio', audioBlob, 'recording.webm');
            if (createNote) {
                formData.append('create_note', 'true');
                formData.append('note_type', noteType);
            }

            const url = `${API.baseUrl}/voice/transcribe`;
            const response = await fetch(url, {
                method: 'POST',
                body: formData
            });

            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || 'Transcription failed');
            }
            return data;
        }
    },

    // Cleanup API
    cleanup: {
        /**
         * Generate AI cleanup preview
         */
        async generate(noteId) {
            return API.request(`/notes/${noteId}/cleanup`, {
                method: 'POST'
            });
        },

        /**
         * Apply cleanup to a note
         */
        async apply(noteId, cleanedText) {
            return API.request(`/notes/${noteId}/apply-cleanup`, {
                method: 'POST',
                body: { cleaned_text: cleanedText }
            });
        }
    },

    // Version API
    versions: {
        /**
         * Get version history for a note
         */
        async getAll(noteId) {
            return API.request(`/notes/${noteId}/versions`);
        },

        /**
         * Restore a note to a previous version
         */
        async restore(noteId, versionNumber) {
            return API.request(`/notes/${noteId}/restore/${versionNumber}`, {
                method: 'POST'
            });
        }
    },

    // Duplicates API
    duplicates: {
        /**
         * Get pending duplicates
         */
        async getPending() {
            return API.request('/duplicates');
        },

        /**
         * Check content for duplicates
         */
        async check(content, excludeNoteId = null) {
            return API.request('/duplicates/check', {
                method: 'POST',
                body: { content, exclude_note_id: excludeNoteId }
            });
        },

        /**
         * Dismiss a duplicate candidate
         */
        async dismiss(candidateId) {
            return API.request(`/duplicates/${candidateId}/dismiss`, {
                method: 'POST'
            });
        },

        /**
         * Merge two notes
         */
        async merge(candidateId, targetNoteId, sourceNoteId, mergeMode = 'append') {
            return API.request(`/duplicates/${candidateId}/merge`, {
                method: 'POST',
                body: { target_note_id: targetNoteId, source_note_id: sourceNoteId, merge_mode: mergeMode }
            });
        }
    },

    // Collections API
    collections: {
        /**
         * Get all collections
         */
        async getAll() {
            return API.request('/collections');
        },

        /**
         * Get a single collection with notes
         */
        async get(id) {
            return API.request(`/collections/${id}`);
        },

        /**
         * Create a collection
         */
        async create(data) {
            return API.request('/collections', {
                method: 'POST',
                body: data
            });
        },

        /**
         * Update a collection
         */
        async update(id, data) {
            return API.request(`/collections/${id}`, {
                method: 'PUT',
                body: data
            });
        },

        /**
         * Delete a collection
         */
        async delete(id) {
            return API.request(`/collections/${id}`, {
                method: 'DELETE'
            });
        },

        /**
         * Accept a system-suggested collection
         */
        async accept(id) {
            return API.request(`/collections/${id}/accept`, {
                method: 'POST'
            });
        },

        /**
         * Dismiss a system-suggested collection
         */
        async dismiss(id) {
            return API.request(`/collections/${id}/dismiss`, {
                method: 'POST'
            });
        },

        /**
         * Add a note to a collection
         */
        async addNote(collectionId, noteId) {
            return API.request(`/collections/${collectionId}/notes`, {
                method: 'POST',
                body: { note_id: noteId }
            });
        },

        /**
         * Remove a note from a collection
         */
        async removeNote(collectionId, noteId) {
            return API.request(`/collections/${collectionId}/notes/${noteId}`, {
                method: 'DELETE'
            });
        }
    }
};

// Export for use in other modules
window.API = API;
