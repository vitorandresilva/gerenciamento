from django.conf import settings
from rest_framework import serializers

from uploader.helpers.files import CONTENT_TYPE_JPG, CONTENT_TYPE_PNG, get_content_type
from uploader.models import Image


class ImageUploadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Image
        fields = ["attachment_key", "file", "description", "uploaded_on", "url"]
        read_only_fields = ["attachment_key", "uploaded_on", "url"]
        extra_kwargs = {"file": {"write_only": True}}

    def validate_file(self, value):
        valid_content_types = [CONTENT_TYPE_JPG, CONTENT_TYPE_PNG]
        if get_content_type(value) not in valid_content_types:
            raise serializers.ValidationError("Invalid or corrupted image.")
        if value.size > settings.IMAGE_UPLOAD_MAX_SIZE:
            raise serializers.ValidationError("A imagem excede o tamanho máximo permitido.")
        return value


class ImageAttachmentField(serializers.SlugRelatedField):
    def __init__(self, **kwargs):
        super().__init__(slug_field="attachment_key", queryset=Image.objects.none(), **kwargs)

    def get_queryset(self):
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return Image.objects.none()
        return Image.objects.filter(uploaded_by=request.user)

    def to_internal_value(self, data):
        attachment_key = serializers.UUIDField().run_validation(data)
        return super().to_internal_value(attachment_key)


class ImageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Image
        fields = ["url", "description", "uploaded_on"]
        read_only_fields = ["url", "attachment_key", "uploaded_on"]

    def create(self, validated_data):
        raise NotImplementedError("Use ImageUploadSerializer to create images.")
