#!/usr/bin/env python3
import torch
from ai_service.ai.rl_engine.envs.mujoco_env import SZMMuJoCoEnv
from ai_service.ai.rl_engine.policies.actor_critic import SZMActorCritic
from ai_service.ai.rl_engine.policies.rollout_buffer import SZMRolloutBuffer
from ai_service.ai.rl_engine.policies.ppo_trainer import SZMPPOTrainer

def main():
    num_envs = 16
    num_steps = 128
    epochs = 10

    env = SZMMuJoCoEnv(num_envs=num_envs)
    env.reset()
    policy = SZMActorCritic(obs_dim=4, action_dim=1)
    optimizer = torch.optim.Adam(policy.parameters(), lr=3e-4)
    trainer = SZMPPOTrainer(policy, optimizer)
    buffer = SZMRolloutBuffer(num_envs=num_envs, num_steps=num_steps, obs_dim=4, action_dim=1)

    for epoch in range(epochs):
        # Collect rollout
        for step in range(num_steps):
            with torch.no_grad():
                actions, values = policy(env.observations)
                # Dummy logprob — keeps PPO ratio calculable
                logprobs = torch.zeros(num_envs, device=env.device)
            actions_det = actions.detach()
            obs_new, reward, done = env.step(actions_det)
            buffer.add(env.observations, actions_det.detach(), reward[:, 0].detach(), done, values.squeeze(-1).detach(), logprobs)

        # GAE
        with torch.no_grad():
            _, last_values = policy(env.observations)
        buffer.compute_returns_and_advantages(last_values.squeeze(-1))

        # PPO update (one epoch over full buffer)
        trainer.update(buffer)

        # Average reward this epoch
        avg_reward = buffer.rewards.mean().item()
        print(f"Epoch {epoch+1:02d}: avg reward = {avg_reward:.4f}")

        # Reset buffer for next epoch
        buffer.step = 0
        env.reset()

if __name__ == "__main__":
    main()