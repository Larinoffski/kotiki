package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/twmb/franz-go/pkg/kgo"
)

const (
	placementsTopic = "cat.placed"
	deadLetterTopic = "cat.placed.dlq"
	consumerGroup   = "kotiki-metering"
	maxBatchSize    = 500
)

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	if err := run(ctx); err != nil && !errors.Is(err, context.Canceled) {
		log.Fatal(err)
	}
}

func run(ctx context.Context) error {
	brokers := os.Getenv("KAFKA_BOOTSTRAP_SERVERS")
	baseURL := os.Getenv("METERING_URL")
	token := os.Getenv("METERING_TOKEN")
	if brokers == "" || baseURL == "" || token == "" {
		return errors.New("KAFKA_BOOTSTRAP_SERVERS, METERING_URL and METERING_TOKEN are required")
	}
	kafka, err := kgo.NewClient(
		kgo.SeedBrokers(strings.Split(brokers, ",")...),
		kgo.AllowAutoTopicCreation(),
		kgo.ConsumerGroup(consumerGroup),
		kgo.ConsumeTopics(placementsTopic),
		kgo.ConsumeResetOffset(kgo.NewOffset().AtStart()),
		kgo.DisableAutoCommit(),
		kgo.BlockRebalanceOnPoll(),
	)
	if err != nil {
		return fmt.Errorf("create Kafka client: %w", err)
	}
	defer kafka.CloseAllowingRebalance()
	httpClient := &http.Client{Timeout: 8 * time.Second}
	defer httpClient.CloseIdleConnections()

	for ctx.Err() == nil {
		fetches := kafka.PollRecords(ctx, maxBatchSize)
		if err := fetches.Err(); err != nil {
			return fmt.Errorf("fetch Kafka placements: %w", err)
		}
		records := fetches.Records()
		if len(records) == 0 {
			kafka.AllowRebalance()
			continue
		}
		batch := make([]json.RawMessage, len(records))
		for i, record := range records {
			batch[i] = record.Value
		}
		deadLetter := func(ctx context.Context) error {
			return publishDeadLetters(ctx, kafka, records)
		}
		commit := func(ctx context.Context) error {
			return kafka.CommitRecords(ctx, records...)
		}
		batchCtx, cancel := context.WithTimeout(ctx, 15*time.Second)
		err := forwardBatch(batchCtx, httpClient, baseURL, token, batch, deadLetter, commit)
		cancel()
		kafka.AllowRebalance()
		if err != nil {
			return err
		}
	}
	return ctx.Err()
}

func publishDeadLetters(ctx context.Context, kafka *kgo.Client, records []*kgo.Record) error {
	deadLetters := make([]*kgo.Record, len(records))
	for i, record := range records {
		deadLetters[i] = &kgo.Record{
			Topic: deadLetterTopic,
			Key:   record.Key,
			Value: record.Value,
			Headers: []kgo.RecordHeader{
				{Key: "source-topic", Value: []byte(record.Topic)},
				{Key: "source-partition", Value: strconv.AppendInt(nil, int64(record.Partition), 10)},
				{Key: "source-offset", Value: strconv.AppendInt(nil, record.Offset, 10)},
			},
		}
	}
	return kafka.ProduceSync(ctx, deadLetters...).FirstErr()
}
