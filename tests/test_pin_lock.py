import unittest

from app import create_app


class PinLockTests(unittest.TestCase):
    def _create_client(self, enabled, pin='123456'):
        app = create_app()
        app.config.update(
            TESTING=True,
            PIN_LOCK_ENABLED=enabled,
            APP_PIN=pin,
            SECRET_KEY='test-secret',
        )
        return app.test_client()

    def test_dev_mode_without_pin_lock_stays_open(self):
        client = self._create_client(enabled=False)

        root_response = client.get('/')
        api_response = client.get('/api/notes')

        self.assertEqual(root_response.status_code, 200)
        self.assertEqual(api_response.status_code, 200)

    def test_locked_mode_redirects_root_and_blocks_api(self):
        client = self._create_client(enabled=True)

        root_response = client.get('/')
        api_response = client.get('/api/notes')

        self.assertEqual(root_response.status_code, 302)
        self.assertIn('/unlock?next=/', root_response.headers.get('Location', ''))
        self.assertEqual(api_response.status_code, 401)

    def test_unlock_with_valid_pin_grants_access(self):
        client = self._create_client(enabled=True, pin='246810')

        invalid = client.post('/unlock', data={'pin': '999999'})
        self.assertEqual(invalid.status_code, 200)
        self.assertIn(b'Invalid PIN', invalid.data)

        unlock = client.post('/unlock', data={'pin': '246810'})
        self.assertEqual(unlock.status_code, 302)
        self.assertEqual(unlock.headers.get('Location'), '/')

        root_after_unlock = client.get('/')
        api_after_unlock = client.get('/api/notes')

        self.assertEqual(root_after_unlock.status_code, 200)
        self.assertEqual(api_after_unlock.status_code, 200)

    def test_lock_route_clears_session_and_requires_pin_again(self):
        client = self._create_client(enabled=True, pin='246810')

        client.post('/unlock', data={'pin': '246810'})
        lock_response = client.get('/lock')
        self.assertEqual(lock_response.status_code, 302)
        self.assertEqual(lock_response.headers.get('Location'), '/unlock')

        root_response = client.get('/')
        self.assertEqual(root_response.status_code, 302)
        self.assertIn('/unlock?next=/', root_response.headers.get('Location', ''))


if __name__ == '__main__':
    unittest.main()
