FROM golang:1.24-alpine AS build
WORKDIR /src
COPY serving/scorer/ ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /scorer ./cmd/scorer

FROM gcr.io/distroless/static:nonroot
COPY --from=build /scorer /scorer
COPY serving/model/bundle.json.gz /model/bundle.json.gz
EXPOSE 8080
ENTRYPOINT ["/scorer", "-bundle", "/model/bundle.json.gz", "-addr", ":8080"]
