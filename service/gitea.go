package main

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"strings"
)

type giteaUser struct {
	FullName string `json:"full_name"`
	Login    string
	Username string
}

func (u giteaUser) name() string {
	if u.FullName != "" {
		return u.FullName
	}
	if u.Login != "" {
		return u.Login
	}
	return u.Username
}

func (h hooks) giteaPush(repository, group string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if h.giteaSecret == "" {
			w.WriteHeader(http.StatusServiceUnavailable)
			return
		}
		body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, 8<<20))
		if err != nil {
			w.WriteHeader(http.StatusBadRequest)
			return
		}
		signature, err := hex.DecodeString(r.Header.Get("X-Gitea-Signature"))
		mac := hmac.New(sha256.New, []byte(h.giteaSecret))
		mac.Write(body)
		if err != nil || !hmac.Equal(signature, mac.Sum(nil)) {
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		if r.Header.Get("X-Gitea-Event") != "push" {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		var p struct {
			Repository struct {
				FullName string `json:"full_name"`
			}
			Ref, After     string
			HeadCommit     struct{ Message string } `json:"head_commit"`
			Commits        []struct{ ID, Message string }
			Pusher, Sender giteaUser
		}
		if err := json.Unmarshal(body, &p); err != nil || p.Ref == "" || p.Repository.FullName == "" {
			w.WriteHeader(http.StatusBadRequest)
			return
		}
		branch, ok := strings.CutPrefix(p.Ref, "refs/heads/")
		if !strings.EqualFold(p.Repository.FullName, repository) || !ok || branch == "" || strings.Trim(p.After, "0") == "" {
			w.WriteHeader(http.StatusNoContent)
			return
		}

		msg := p.HeadCommit.Message
		if msg == "" && len(p.Commits) > 0 {
			msg = p.Commits[len(p.Commits)-1].Message
			for _, commit := range p.Commits {
				if commit.ID == p.After {
					msg = commit.Message
					break
				}
			}
		}
		user := p.Pusher.name()
		if user == "" {
			user = p.Sender.name()
		}
		delivery := r.Header.Get("X-Gitea-Delivery")
		if delivery != "" {
			delivery = "gitea:" + delivery
		}
		h.sendPush(w, r, group, group, delivery, pushVars(p.Ref, msg, user, group))
	}
}
