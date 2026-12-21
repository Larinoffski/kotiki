package main

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"reflect"
	"slices"
	"testing"
)

func TestForwardBatch(t *testing.T) {
	const token = "test-token"
	batch := []json.RawMessage{json.RawMessage(`{
		"event_id":"00000000-0000-7000-8000-000000000001",
		"tenant_id":"red", "subject_id":"player-digest",
		"meter":"cats_placed", "quantity":1, "occurred_at":"2026-12-20T10:00:00Z",
		"x":1, "y":2, "color":"#ff595e", "team":"red"
	}`)}
	wantBody := map[string][]map[string]any{
		"events": {{
			"event_id":    "00000000-0000-7000-8000-000000000001",
			"tenant_id":   "red",
			"subject_id":  "player-digest",
			"meter":       "cats_placed",
			"quantity":    float64(1),
			"occurred_at": "2026-12-20T10:00:00Z",
		}},
	}
	deadLetterError := errors.New("DLQ unavailable")

	tests := []struct {
		name        string
		status      int
		deadLetter  error
		wantActions []string
		wantError   bool
	}{
		{"accepted", http.StatusOK, nil, []string{"commit"}, false},
		{"rejected", http.StatusBadRequest, nil, []string{"dead-letter", "commit"}, false},
		{"dead-letter unavailable", http.StatusBadRequest, deadLetterError, []string{"dead-letter"}, true},
		{"metering unavailable", http.StatusServiceUnavailable, nil, nil, true},
		{"metering throttled", http.StatusTooManyRequests, nil, nil, true},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Method != http.MethodPost || r.URL.Path != "/v1/events" {
					t.Errorf("request = %s %s, want POST /v1/events", r.Method, r.URL.Path)
				}
				if auth := r.Header.Get("Authorization"); auth != "Bearer "+token {
					t.Error("missing expected metering authorization")
				}
				var body map[string][]map[string]any
				if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
					t.Errorf("decode metering request: %v", err)
				} else if !reflect.DeepEqual(body, wantBody) {
					t.Errorf("request body = %#v, want %#v", body, wantBody)
				}
				w.WriteHeader(test.status)
			}))
			defer server.Close()

			var actions []string
			deadLetter := func(context.Context) error {
				actions = append(actions, "dead-letter")
				return test.deadLetter
			}
			commit := func(context.Context) error {
				actions = append(actions, "commit")
				return nil
			}
			err := forwardBatch(t.Context(), server.Client(), server.URL, token, batch, deadLetter, commit)
			if (err != nil) != test.wantError {
				t.Errorf("forwardBatch error = %v, want error: %t", err, test.wantError)
			}
			if !slices.Equal(actions, test.wantActions) {
				t.Errorf("actions = %v, want %v", actions, test.wantActions)
			}
		})
	}
}
