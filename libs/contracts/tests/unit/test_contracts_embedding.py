"""gRPC contract of the assignment: ``embedding.EmbeddingService/Embed(EmbedRequest{text}) -> EmbedResponse{vector}``."""

from __future__ import annotations

from google.protobuf.descriptor import FieldDescriptor
from wse_contracts.embedding import EMBED_METHOD, SERVICE_NAME, EmbedRequest, EmbedResponse, embedding_pb2


def test_service_and_method_names_are_the_assignment() -> None:
    service = embedding_pb2.DESCRIPTOR.services_by_name["EmbeddingService"]

    assert service.full_name == SERVICE_NAME == "embedding.EmbeddingService"
    assert [method.name for method in service.methods] == ["Embed"]
    assert EMBED_METHOD == "/embedding.EmbeddingService/Embed"
    assert service.methods_by_name["Embed"].input_type.full_name == "embedding.EmbedRequest"
    assert service.methods_by_name["Embed"].output_type.full_name == "embedding.EmbedResponse"


def test_messages_are_the_assignment() -> None:
    text = EmbedRequest.DESCRIPTOR.fields_by_name["text"]
    vector = EmbedResponse.DESCRIPTOR.fields_by_name["vector"]

    assert (text.number, text.type) == (1, FieldDescriptor.TYPE_STRING)
    assert (vector.number, vector.type, vector.is_repeated) == (1, FieldDescriptor.TYPE_FLOAT, True)


def test_vector_survives_the_wire() -> None:
    wire = EmbedResponse(vector=[0.5, -0.25]).SerializeToString()

    assert list(EmbedResponse.FromString(wire).vector) == [0.5, -0.25]
