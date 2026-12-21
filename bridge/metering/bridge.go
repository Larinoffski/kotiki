package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
)

type meteringEvent struct {
	EventID    json.RawMessage `json:"event_id"`
	TenantID   json.RawMessage `json:"tenant_id"`
	SubjectID  json.RawMessage `json:"subject_id"`
	Meter      json.RawMessage `json:"meter"`
	Quantity   json.RawMessage `json:"quantity"`
	OccurredAt json.RawMessage `json:"occurred_at"`
}

func forwardBatch(
	ctx context.Context,
	client *http.Client,
	baseURL, token string,
	batch []json.RawMessage,
	deadLetter, commit func(context.Context) error,
) error {
	events := make([]meteringEvent, len(batch))
	for i, record := range batch {
		if err := json.Unmarshal(record, &events[i]); err != nil {
			return fmt.Errorf("decode placement event: %w", err)
		}
	}
	body, err := json.Marshal(struct {
		Events []meteringEvent `json:"events"`
	}{Events: events})
	if err != nil {
		return fmt.Errorf("encode metering batch: %w", err)
	}
	req, err := http.NewRequestWithContext(
		ctx, http.MethodPost, strings.TrimRight(baseURL, "/")+"/v1/events", bytes.NewReader(body),
	)
	if err != nil {
		return fmt.Errorf("create metering request: %w", err)
	}
	req.Header.Set("Authorization", "Bearer "+token)
	req.Header.Set("Content-Type", "application/json")
	response, err := client.Do(req)
	if err != nil {
		return fmt.Errorf("send metering batch: %w", err)
	}
	_, _ = io.Copy(io.Discard, io.LimitReader(response.Body, 32<<10))
	_ = response.Body.Close()

	switch response.StatusCode {
	case http.StatusOK:
	case http.StatusBadRequest:
		if err := deadLetter(ctx); err != nil {
			return fmt.Errorf("publish rejected metering batch to DLQ: %w", err)
		}
	default:
		return fmt.Errorf("metering rejected batch with HTTP %d", response.StatusCode)
	}
	if err := commit(ctx); err != nil {
		return fmt.Errorf("commit Kafka offsets: %w", err)
	}
	return nil
}
