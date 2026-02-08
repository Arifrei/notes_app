"""
OpenAI API Client Wrapper
Handles all interactions with OpenAI APIs: chat, embeddings, and transcription.
"""
import json
from typing import List, Dict, Optional, Any
from openai import OpenAI
from flask import current_app


class OpenAIClient:
    """Wrapper for OpenAI API interactions."""

    _client = None

    @classmethod
    def get_client(cls) -> OpenAI:
        """Get or create OpenAI client instance."""
        if cls._client is None:
            api_key = current_app.config.get('OPENAI_API_KEY')
            if not api_key:
                raise ValueError("OPENAI_API_KEY not configured")
            cls._client = OpenAI(api_key=api_key)
        return cls._client

    @classmethod
    def chat(
        cls,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 2000,
        response_format: Optional[Dict] = None
    ) -> str:
        """
        Send a chat completion request.

        Args:
            messages: List of message dicts with 'role' and 'content'
            model: Model to use (defaults to config CHAT_MODEL)
            temperature: Sampling temperature (0-2)
            max_tokens: Maximum tokens in response
            response_format: Optional response format (e.g., {"type": "json_object"})

        Returns:
            The assistant's response text
        """
        client = cls.get_client()
        model = model or current_app.config.get('CHAT_MODEL', 'gpt-4o-mini')

        kwargs = {
            'model': model,
            'messages': messages,
            'temperature': temperature,
            'max_tokens': max_tokens
        }

        if response_format:
            kwargs['response_format'] = response_format

        response = client.chat.completions.create(**kwargs)
        return response.choices[0].message.content

    @classmethod
    def chat_json(
        cls,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        temperature: float = 0.3
    ) -> Dict[str, Any]:
        """
        Send a chat request expecting JSON response.

        Args:
            messages: List of message dicts
            model: Model to use
            temperature: Sampling temperature (lower for more consistent JSON)

        Returns:
            Parsed JSON response as dict
        """
        response = cls.chat(
            messages=messages,
            model=model,
            temperature=temperature,
            response_format={"type": "json_object"}
        )
        return json.loads(response)

    @classmethod
    def generate_embedding(
        cls,
        text: str,
        model: Optional[str] = None
    ) -> List[float]:
        """
        Generate an embedding vector for text.

        Args:
            text: Text to embed
            model: Embedding model (defaults to config EMBEDDING_MODEL)

        Returns:
            List of floats representing the embedding vector
        """
        client = cls.get_client()
        model = model or current_app.config.get('EMBEDDING_MODEL', 'text-embedding-3-small')

        # Truncate text if too long (model has 8191 token limit)
        # Rough estimate: 4 chars per token
        max_chars = 30000
        if len(text) > max_chars:
            text = text[:max_chars]

        response = client.embeddings.create(
            model=model,
            input=text
        )
        return response.data[0].embedding

    @classmethod
    def generate_embeddings_batch(
        cls,
        texts: List[str],
        model: Optional[str] = None
    ) -> List[List[float]]:
        """
        Generate embeddings for multiple texts in a single request.

        Args:
            texts: List of texts to embed
            model: Embedding model

        Returns:
            List of embedding vectors
        """
        client = cls.get_client()
        model = model or current_app.config.get('EMBEDDING_MODEL', 'text-embedding-3-small')

        # Truncate texts if needed
        max_chars = 30000
        truncated = [t[:max_chars] if len(t) > max_chars else t for t in texts]

        response = client.embeddings.create(
            model=model,
            input=truncated
        )

        # Sort by index to maintain order
        embeddings = sorted(response.data, key=lambda x: x.index)
        return [e.embedding for e in embeddings]

    @classmethod
    def transcribe(
        cls,
        audio_file,
        model: Optional[str] = None,
        language: str = 'en'
    ) -> str:
        """
        Transcribe audio to text using Whisper.

        Args:
            audio_file: File-like object or path to audio file
            model: Whisper model (defaults to config WHISPER_MODEL)
            language: Language code

        Returns:
            Transcribed text
        """
        client = cls.get_client()
        model = model or current_app.config.get('WHISPER_MODEL', 'whisper-1')

        response = client.audio.transcriptions.create(
            model=model,
            file=audio_file,
            language=language
        )
        return response.text


# Convenience functions
def chat(messages: List[Dict[str, str]], **kwargs) -> str:
    """Shortcut for OpenAIClient.chat()"""
    return OpenAIClient.chat(messages, **kwargs)


def chat_json(messages: List[Dict[str, str]], **kwargs) -> Dict:
    """Shortcut for OpenAIClient.chat_json()"""
    return OpenAIClient.chat_json(messages, **kwargs)


def embed(text: str) -> List[float]:
    """Shortcut for OpenAIClient.generate_embedding()"""
    return OpenAIClient.generate_embedding(text)


def embed_batch(texts: List[str]) -> List[List[float]]:
    """Shortcut for OpenAIClient.generate_embeddings_batch()"""
    return OpenAIClient.generate_embeddings_batch(texts)


def transcribe(audio_file) -> str:
    """Shortcut for OpenAIClient.transcribe()"""
    return OpenAIClient.transcribe(audio_file)
