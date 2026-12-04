# Le due interrogazioni fissano la semantica del filtro opzionale, usato solo quando il
# chiamante indica una collezione.

from unittest.mock import Mock
from uuid import uuid4

from app.repositories.conversation.postgres import PostgresConversationRepository


def test_get_all_without_collection_id_does_not_filter_collection_scope():
    session = Mock()
    session.scalars.return_value.all.return_value = []

    PostgresConversationRepository(session).get_all()

    query = str(session.scalars.call_args.args[0])
    assert "WHERE" not in query


def test_get_all_with_collection_id_filters_to_that_collection():
    session = Mock()
    session.scalars.return_value.all.return_value = []
    collection_id = uuid4()

    PostgresConversationRepository(session).get_all(collection_id)

    query = str(session.scalars.call_args.args[0])
    assert "conversations.collection_id =" in query
