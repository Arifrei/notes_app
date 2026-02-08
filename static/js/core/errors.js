/**
 * Centralized Error Handler
 * Expects errors with shape: { status, data, message }
 * (normalized by API wrapper)
 */
const ErrorHandler = {
    handle(error, context = '') {
        console.error(`[${context}]`, error);

        // Handle duplicate detection (409 Conflict)
        if (error.status === 409 && error.data?.status === 'duplicate_detected') {
            return this.handleDuplicate(error.data);
        }

        // Handle validation errors (400)
        if (error.status === 400) {
            Toast.error(error.data?.error || 'Invalid request');
            return;
        }

        // Handle not found (404)
        if (error.status === 404) {
            Toast.error('Not found');
            return;
        }

        // Handle network errors
        if (error.status === 0) {
            Toast.error('Network error. Please check your connection.');
            return;
        }

        // Handle server errors (500+)
        if (error.status >= 500) {
            Toast.error('Server error. Please try again later.');
            return;
        }

        // Generic error
        const message = error.data?.error || error.message || 'An unexpected error occurred';
        Toast.error(message);
    },

    handleDuplicate(data) {
        if (typeof DuplicateFeature !== 'undefined') {
            DuplicateFeature.showCreationWarning(data.duplicates);
        } else {
            Toast.warning('Potential duplicate detected');
        }
    }
};

window.ErrorHandler = ErrorHandler;
